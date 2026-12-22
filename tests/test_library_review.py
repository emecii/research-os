import json
from unittest.mock import patch
import unittest
from urllib.parse import parse_qs, urlsplit

from reasoning import perform
from library_review import Unavailable


def item(i):
    return {
        "DOI": f"10.1234/sample-{i}",
        "title": [f"Latency measurements {i}"],
        "container-title": ["Example publication"],
        "published": {"date-parts": [[2020]]},
    }


def bibliography(limit=2):
    return dict(
        objective="private objective",
        context="private notes",
        results=[],
        steps=[],
        stage="plan",
        max_steps=limit,
        literature_query="latency & throughput",
    )


def run(job):
    return perform(job, "cpu", "cpu", 30)


def forward(job):
    job.update(run(job))
    for i in range(len(job["steps"])):
        job.update(stage="execute", index=i)
        job["results"].append(run(job))
    job["stage"] = "verify"


def fetch(url, timeout):
    if "?" in url:
        return {"items": [item(1), {}, item(2), item(1), item(3)]}
    return item(int(url[-1]))


class BibliographyTests(unittest.TestCase):
    @patch("library_review._fetch", side_effect=fetch)
    def test_bibliography(self, get):
        for limit in [1, 2]:
            job = bibliography(limit)
            forward(job)
            self.assertEqual(len(job["steps"]), limit)
            result = run(job)
            self.assertEqual(result["verdict"], "supported")
            self.assertIn("https://doi.org/10.1234/sample-1", result["evidence"])
            self.assertIn("2020", result["evidence"])
            self.assertIn("Example publication", result["evidence"])
            self.assertIn("latency", result["evidence"])
        for call in get.call_args_list:
            url = urlsplit(call.args[0])
            self.assertEqual(url.netloc, "api.crossref.org")
            self.assertNotIn("private", call.args[0])
            if url.query:
                self.assertEqual(
                    parse_qs(url.query)["query.bibliographic"], ["latency & throughput"]
                )

    @patch("library_review._fetch", side_effect=fetch)
    def test_tampered_record_cannot_select_verification_url(self, get):
        job = bibliography()
        forward(job)
        job["results"][0]["evidence"] = "https://untrusted.invalid/10.1234/private"
        self.assertEqual(run(job)["verdict"], "disputed")
        self.assertNotIn("untrusted", str(get.call_args_list))

    @patch("library_review._fetch", side_effect=fetch)
    def test_unavailable_or_changed(self, get):
        job = bibliography()
        forward(job)
        get.side_effect = [{"items": [item(1)]}, dict(item(1), title=["Changed"])]
        self.assertEqual(run(job)["verdict"], "disputed")
        get.side_effect = Unavailable()
        self.assertEqual(run(job)["verdict"], "inconclusive")
        get.side_effect = None
        get.return_value = {"items": []}
        self.assertEqual(run(job)["verdict"], "inconclusive")

    @patch("library_review._fetch", side_effect=fetch)
    @patch("worker.invoke")
    def test_external_screen_with_metadata(self, invoke, get):
        job = bibliography()
        forward(job)
        invoke.return_value = json.dumps(
            dict(
                verdict="inconclusive",
                summary="Coverage uncertain",
                evidence="Limited selection.",
            )
        )
        self.assertEqual(perform(job, "claude", "test", 20)["verdict"], "inconclusive")
        payload = invoke.call_args.args[1]
        self.assertIn("untrusted_crossref_metadata", payload)
        self.assertIn("10.1234/sample-2", payload)

    @patch("library_review.build_opener")
    def test_retrieval_limits(self, opener):
        job = bibliography()
        job.update(run(job))
        opener.assert_not_called()
        job.update(stage="execute", index=0)
        body = opener.return_value.open.return_value.__enter__.return_value
        body.read.return_value = b"x" * 2_000_001
        self.assertIn("incomplete", run(job)["summary"])
        self.assertEqual(body.read.call_args.args, (2_000_001,))
