# Threat Brief: "Overdue Invoice" Phishing Campaign

*Fictional sample brief for testing Cybermind. Campaign details and indicators are invented; domains and IPs use reserved example ranges.*

## Summary

Between 2 and 20 February 2026 a phishing campaign targeted accounts-payable staff at mid-sized logistics companies with emails titled "Overdue Invoice – Final Notice". The campaign is tracked internally as GREYLEDGER. 1,340 emails reached 27 organisations; 61 users clicked and 9 entered credentials.

## Delivery

Emails came from look-alike domains such as northwind-billing.example and pay-northwlnd.example, registered less than 48 hours before use. Each email carried an HTML attachment named Invoice_Feb.html that opened a fake Microsoft 365 sign-in page. The page was hosted on 192.0.2.77 and relayed credentials and MFA codes in real time, an adversary-in-the-middle technique mapped to ATT&CK T1557.

## Techniques

The campaign used spearphishing attachments (T1566.001), adversary-in-the-middle credential capture (T1557) and, after login, inbox rules that moved replies containing the word "invoice" to the RSS Feeds folder to hide them from victims (T1564.008).

## Detection

Look for inbox rules created within an hour of a new sign-in from an unfamiliar IP, HTML attachments from domains registered in the last 7 days, and sign-ins whose session token is reused from a different country within minutes.

## Response

Revoke sessions, not just passwords: the stolen session cookies stayed valid after password resets at 4 of the 9 affected organisations. Remove the hidden inbox rules, block the look-alike domains, and require phishing-resistant MFA such as FIDO2 keys for finance staff.
