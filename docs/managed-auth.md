# Managed email sign-in

Research OS uses Supabase Auth for email verification. The lab keeps its own membership list and research database. An email address alone grants no project access. A direct Google web login is a separate optional integration.

1. Create a dedicated Supabase project. Enable email authentication, disable public signup after provisioning your invited users and keep email confirmation enabled. Configure the Magic Link template to display the one-time code using `{{ .Token }}`. Use a short expiry and provider rate limits.
2. Configure a production mail provider for colleagues. Supabase’s built-in sender is limited to organization team addresses and has low delivery limits. See [Supabase SMTP](https://supabase.com/docs/guides/auth/auth-smtp).
3. Set `RESEARCH_OS_SUPABASE_URL` to the project HTTPS origin and `RESEARCH_OS_SUPABASE_KEY` to the publishable key beginning with `sb_publishable_`. Restart the lab service. The browser and Mac use these public values. Never configure a secret or service-role key here.
4. Provision the user in Supabase Auth. Confirm the correct member number with the owner and use the command below on the lab host. Each person needs a separate active membership. A new invitation cannot overwrite an existing one.

```sh
python lab_access.py --db /data/lab.db list --project pilot
python managed_auth.py --db /data/lab.db invite MEMBER_ID MEMBER_EMAIL
```

Choose a cloud destination in Studio or visit the dashboard or Problems page. Request a code and type it into the same login screen. The lab checks the verified email with Supabase, then pins the provider account ID to the invitation. The server stores a digest of each Studio session. Sessions expire after 30 days by default or sooner when the underlying lab code expires. Set `RESEARCH_OS_STUDIO_SESSION_DAYS` to change the limit. Studio saves only a scoped lab session in Keychain and restores it on a cloud action. Disconnect to remove it. Browser dashboard sessions stay read-only.

Revoke managed access with `python managed_auth.py --db /data/lab.db unlink MEMBER_ID`. This invalidates Supabase-derived Studio sessions. Revoke the underlying lab credential to disable all access including already-issued dashboard sessions. Disabling the user only in Supabase does not terminate existing lab sessions.

Without configuration the email option stays hidden. Personal lab codes still work. Run `PYTHONPATH=. python checks/managed_ui.py` for a browser test with simulated provider requests and real lab sessions.
