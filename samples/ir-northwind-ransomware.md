# Incident Report: Ransomware Intrusion at Northwind Freight

*Fictional sample report for testing Cybermind. Organisation, people and indicators are invented; IP addresses use documentation ranges.*

## Executive summary

On 14 March 2026 Northwind Freight's on-call engineer found file servers in the Leeds depot encrypted with the extension `.nwlock`. The attackers had been inside the network for 11 days before encryption. Initial access was through an unpatched VPN appliance vulnerable to CVE-2024-3400. 46 servers and 212 laptops were encrypted; no payment was made, and operations were restored from offline backups within 4 days.

## Timeline

On 3 March 2026 the attackers exploited CVE-2024-3400 on the perimeter VPN appliance and dropped a web shell. On 5 March they used a stolen service account, svc-backup, to log in to a domain controller over RDP. Between 6 and 12 March they ran AdFind and SharpHound to map Active Directory and staged 38 GB of HR and finance data in C:\PerfLogs\tmp. On 12 March the data was exfiltrated to 203.0.113.45 using rclone over HTTPS. On 14 March at 02:10 UTC the ransomware was pushed to hosts through a malicious Group Policy Object named "Printer Update".

## Indicators of compromise

The command-and-control server was 198.51.100.23 on port 443. Exfiltration went to 203.0.113.45. The ransomware binary was named `svchost_upd.exe` with SHA-256 9f2c4b7a1e0d3c5b8a6f4e2d1c0b9a8f7e6d5c4b3a291807f6e5d4c3b2a19081. The web shell was saved as `/var/appweb/sslvpndocs/global-protect/portal/css/bootstrap.min.css`.

## Root cause

The VPN appliance had not received the vendor's hotfix for CVE-2024-3400 because it was excluded from the monthly patch cycle after a failed update in January. The svc-backup account had domain admin rights and a password that had not been rotated since 2021.

## Recommendations

Patch internet-facing appliances within 72 hours of a critical advisory and track exceptions with an owner and an expiry date. Remove domain admin rights from service accounts and rotate their passwords every 90 days. Alert on rclone, AdFind and SharpHound execution. Keep at least one backup copy offline, as Northwind did, because it was the reason recovery took 4 days instead of weeks.
