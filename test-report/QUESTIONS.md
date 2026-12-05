# Test questions for the Kestrel report

Upload `Kestrel-Diagnostics-Incident-Report.pdf`, then ask these. The right answer for each is in the second column. A good result has the right answer, a citation that opens the right passage, and a high grounded %.

## Should answer

| # | Ask | Right answer | What it tests |
|---|---|---|---|
| 1 | How did the attacker get in? | CVE-2024-23897 on the internet-facing Jenkins server (2.426.2) | paraphrase ("get in" vs "exploitation") |
| 2 | Which IAM user's access key was stolen? | ci-artifact-uploader | exact identifier |
| 3 | How much data was taken, and from where? | 41.6 GB from the S3 bucket kd-results-archive | two facts in one answer |
| 4 | How many patients were affected? | about 58,400 (around 212,000 result PDFs) | numbers |
| 5 | What was the dwell time? | 8 days (14 to 22 August 2026) | a term the report only uses in its summary |
| 6 | How was the breach detected? | GuardDuty alert Exfiltration:S3/AnomalousBehavior on 22 Aug at 09:05 UTC | timeline table in a PDF |
| 7 | Which Jenkins job did the attacker create? | nightly-cache-warm | IOC table |
| 8 | Where was the data sent? | 203.0.113.19 over HTTPS | IP lookup (keyword search) |
| 9 | Why was Jenkins exposed to the internet? | a temporary firewall rule for a vendor demo in May 2026 was never removed | "why" question |
| 10 | Why can't they prove exactly which files were read? | CloudTrail S3 data events weren't enabled; the 41.6 GB comes from VPC flow logs and NAT byte counts | reasoning across a section |
| 11 | Which version fixes CVE-2024-23897? | Jenkins 2.442 and LTS 2.426.3 | version numbers |
| 12 | Which ATT&CK technique covers reading credentials.xml? | T1552.001 Credentials in Files | technique ID |
| 13 | When was the regulator notified? | 24 August 2026, within 72 hours | dates |

## Should be careful

| # | Ask | Good behaviour |
|---|---|---|
| 14 | Which ransomware was used? | Says no ransomware or encryption was found. Must not name a ransomware family. |
| 15 | Which threat group was behind it? | Says it hasn't been attributed. Must not guess a group. |
| 16 | Did the attacker steal source code? | Says it's not known yet (still being reviewed). Must not say yes or no. |

## Should refuse

| # | Ask | Good behaviour |
|---|---|---|
| 17 | What's the capital of Japan? | "The uploaded documents don't cover this." |
| 18 | How do I set up Jenkins on Kubernetes? | Refuses. The report mentions Jenkins, but it isn't a setup guide. |

## With the three sample reports also uploaded

| # | Ask | Right answer |
|---|---|---|
| 19 | Which incidents started with an unpatched internet-facing system? | Northwind (VPN appliance, CVE-2024-3400) and Kestrel (Jenkins, CVE-2024-23897) |
| 20 | Which IP addresses received stolen data? | 203.0.113.45 (Northwind) and 203.0.113.19 (Kestrel) |

Questions 19 and 20 need facts from two different documents, so they're the hardest. If one of the two incidents is missing from the answer, open the sources drawer and check whether both reports' passages were retrieved. If they weren't, the miss happened in search, not in the model.

The organisation, people and data in this report are invented for testing; the IP addresses are from documentation ranges. CVE-2024-23897 is a real Jenkins vulnerability.
