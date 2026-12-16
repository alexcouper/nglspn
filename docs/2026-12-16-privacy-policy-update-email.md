# Privacy policy update email (draft)

The `/privacy` policy changed with
[identity verification through Kenni](2026-12-16-kenni-identity-verification.md).
The policy promises an email to registered users on material changes
(`privacy.changes` in `src/web-ui/src/i18n/about/en.json`). This is that email.
Not sent; for review.

## Who it goes to

Every active account that is not a system user. The broadcast resolver drops
inactive and system users from individual recipients anyway
(`services/email/django_impl/query.py`, `resolve_broadcast_recipients`).

Send it once the change has deployed, so the policy it links to is live. The
body is written for accounts that existed before the change; send it soon after
deploy, while nearly every recipient is one.

## How to send it

A `BroadcastEmail` with a blank email type and individual recipients. The only
email type, `competition_results`, reaches opted-in followers of one channel,
not everyone, and there is no "all users" type.

1. Django admin → Broadcast emails → Add
   (`/admin/emails/broadcastemail/add/`). Subject and body below; leave
   *Email type* blank. Save.
2. Recipients: the admin field is an autocomplete, one user at a time. For all
   users, set them from a Django shell on production (`uv run python manage.py
   shell`; how to reach one is in `naglasupan-hq`):

   ```python
   from apps.emails.models import BroadcastEmail
   from apps.users.models import User

   b = BroadcastEmail.objects.get(subject="Privacy policy update", status="draft")
   b.individual_recipients.set(User.objects.filter(is_active=True, is_system_user=False))
   ```

3. Check it: *Preview* (`/admin/emails/broadcastemail/<id>/preview/`, add
   `?format=text` for the plain-text part).
4. *Send* (`/admin/emails/broadcastemail/<id>/send/`) shows the recipient count
   and asks for confirmation; confirming queues `send_broadcast_email`.

What the mechanism adds: the subject goes out as `<subject> - Naglasúpan`,
from `ADMIN_FROM_EMAIL`. The template prints the subject as a heading above the
body and ends with "Manage your email preferences" (a link to
`/profile/following`), "Byggjum, deilum, vöxum saman" and a copyright line.
The body is markdown, not a template: no per-user name, so the greeting is
plain. Existing emails to users are English, as is the policy.

The preferences link in the footer has no bearing on this email: individual
recipients are sent to regardless of email preferences.

## Subject

Privacy policy update

## Body

```markdown
Hi,

We have updated our [privacy policy](https://naglasupan.is/privacy). The change is about how accounts confirm their kennitala.

**What changed**

- New accounts confirm their kennitala once, with electronic ID (rafræn skilríki or Auðkennisappið), through [Kenni](https://www.kenni.is), an Icelandic sign-in service.
- The sign-up form no longer asks for a kennitala.

**What it means for you**

If your account existed before this change, you do not need to do anything. Your account keeps working as before.

If you typed a kennitala when you signed up, it is still stored, but it was never checked. If someone later confirms that number with their own electronic ID, it is removed from your account.

**What we store**

- From Kenni we store the kennitala, and the name on the electronic ID if the account has no name yet. We keep nothing else from Kenni.
- The kennitala is never shown to other users and is not written to our logs. Our staff can see it in the site's administration.

The full policy is at https://naglasupan.is/privacy. Questions go to [admin@naglasupan.is](mailto:admin@naglasupan.is).
```
