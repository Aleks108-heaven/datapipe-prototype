# Security policy

## Reporting a vulnerability

Please report it privately, not in a public issue: open the **Security** tab of this repository and choose **Report a vulnerability**
([direct link](https://github.com/Aleks108-heaven/datapipe-prototype/security/advisories/new)). Only the maintainer sees the report.

Say what you did, what happened and what you expected, and which version and system you used. **Do not attach real data.** A small made-up file
that shows the problem is ideal.

This is a prototype maintained by one person: there is no promised response time and no bug bounty.

## What is supported

Fixes go into the `main` branch and the next release. Older releases are not patched.

## What counts

datapipe reads files that nobody has checked and serves a page on your own computer. Reports about these are especially welcome:

- a data file that crashes the program, fills the memory or disk, or runs something;
- reaching the local page or its actions without the secret link, or from another website;
- personal data appearing where the policy says it is masked, or leaving the computer without you asking;
- a result, checksum or audit log that can be changed without the program noticing.

Known limits are listed in [README.md](README.md#known-limitations-read-before-relying-on-it): for example, nothing is code-signed, and the name
typed at sign-off is not verified.

## Українською

Про вразливість повідомляйте приватно: вкладка **Security**, кнопка **Report a vulnerability**. Не створюйте для цього відкрите обговорення й не
додавайте справжні дані.
