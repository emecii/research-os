import json
import unittest
from session_runner import Stream, unpack


class RunnerTests(unittest.TestCase):
    def test_framing_and_file_only_response(self):
        self.assertEqual(
            unpack("Before\n```file:proof.tex\nA\nB\n```\n[DONE]"),
            dict(
                text="Before\nUpdated file: proof.tex",
                done=True,
                files=[dict(name="proof.tex", content="A\nB\n")],
            ),
        )
        self.assertFalse(unpack("Comment [DONE] inside text")["done"])
        with self.assertRaises(ValueError):
            unpack("[DONE]")

    def test_codex_wire_filters_nonpublic_events(self):
        output = []
        stream = Stream("codex", output.append)
        for kind, text in [
            ("reasoning", "hidden"),
            ("command_execution", "private"),
            ("agent_message", "π"),
        ]:
            payload = (
                json.dumps(
                    dict(
                        type="item.completed", item=dict(type=kind, id=kind, text=text)
                    ),
                    ensure_ascii=False,
                )
                + "\n"
            ).encode()
            for byte in payload:
                stream.feed(bytes([byte]))
        self.assertEqual(stream.finish(), "π")
        self.assertEqual(output, ["π"])

    def test_claude_wire_partial_and_final(self):
        output = []
        stream = Stream("claude", output.append)
        for kind, text in [("thinking_delta", "private"), ("text_delta", "first")]:
            stream.feed(
                (
                    json.dumps(
                        dict(
                            type="stream_event",
                            event=dict(
                                type="content_block_delta",
                                index=1,
                                delta=dict(type=kind, text=text),
                            ),
                        )
                    )
                    + "\n"
                ).encode()
            )
        stream.feed(
            b'{"type":"result","subtype":"success","result":"first and second"}'
        )
        self.assertEqual(stream.finish(), "first and second")
        self.assertEqual(output, ["first"])
        stream = Stream("claude", output.append)
        stream.feed(b'{"type":"result","subtype":"error","result":"not a finding"}')
        with self.assertRaises(RuntimeError):
            stream.finish()
