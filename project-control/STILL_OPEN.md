# Still open

Updated 2026-12-30. Pending work and open decisions. Remove a line when it is done.

## Integrations per society

Requirement (2026-12-30): every society keeps its own keys and configuration, stored against the
society and added at onboarding. In the database, encrypted, not in server env files.

| Integration | Stored per society | Entered by | Still pending |
|---|---|---|---|
| Razorpay | Yes | RWP only | Test-mode run with real test keys |
| Email (SMTP) | Yes | Society admin | A send to a real mail server |
| SMS | Yes (account details) | Society admin | **Provider not chosen; no sender code.** Template approval: confirm with the provider |
| WhatsApp | Yes (account details) | Society admin | **Provider not chosen; no sender code.** Template approval: confirm with the provider |
| OTP codes | RWP's account only | RWP | Needs `OTP_SENDER=smly_apps.notifications.otp.AccountOtpSender` and a working SMS or email account |
| Push (Firebase) | No, one for the platform | Server setup | Service-account key; decide whether per society is needed |

Not built:
- One onboarding view of which integrations a society has set up and which are missing.
- A "send a test message" or "check these keys" action when an account is saved.

To decide:
- Who enters the keys at onboarding: RWP only, or also the society admin? Today Razorpay is RWP only.
- One SMS and one WhatsApp provider for all societies, or a choice per society?
- What a society without its own account does: nothing is sent (today), or RWP's account is used.

## Other pending
- Razorpay: changing a society's account leaves its old payments unrefundable here.
- Repeat the socket check on a real Redis server. Celery worker and beat, and Docker, on a real server.
- A new society admin has access at once; accepting first is not built.
- A deactivated society: RWP cannot read its bills or record cash until reactivating.
- One-off bill creation and stock in/out have no idempotency key.
- No limit on how often a guard raises an emergency. Uploaded files are not virus-scanned.
- Break tests in `TEST.md`: M00 to M02 done; M03 done; M04 done; M05 tested and fixed; M06 tested and fixed; M07 tested and fixed; M08 tested and fixed; M09 tested and fixed; M10 tested and fixed; M11 tested and fixed; M12 tested and fixed; M13 tested and fixed; M14 tested and fixed; M15 tested and fixed; M16 tested and fixed; M17 tested and fixed; M18 tested and fixed; M19 tested and fixed; M20 tested and fixed; M21 tested and fixed 2026-12-31; M22 tested and fixed 2026-12-31.
- Production checks: the unticked lines in `RELEASE_CHECKLIST.md`.
