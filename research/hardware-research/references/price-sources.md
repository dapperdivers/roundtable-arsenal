# Price sources: what worked and what was blocked

Status as of **2026-12-02**, from three real runs. A status is a dated
observation, not a rule: try a blocked source once per task, and if the
result differs, say so in the report and record it in your memory file.

In order of use:

| Source | Gives | Status on 2026-12-02 |
|---|---|---|
| `deals` MCP tools | Live eBay listings; GSA Auctions lots | Available. Read the tool descriptions at run time for what they cover; do not assume sold prices, other sites or fields they do not name. |
| gpusold.com | Completed eBay sales for GPUs, over 14 to 30 day windows | Readable. Third-party figures, **not cross-checked against eBay**; say so next to every number taken from it. GPUs only. |
| eBay search, sold and item pages | Asking and sold prices at the source | Blocked to fetching. Try once; if blocked, one line in "could not verify" and move on. |
| GovDeals | Government surplus lots | Unreadable. Same rule. |
| PublicSurplus | Government surplus lots | Unreadable. Same rule. |
| Reddit | Sale threads, price talk | Unreadable. Same rule. |

For every price, whatever the source:

- label it **sold** or **asking**;
- give the count of sales or listings behind it and the window;
- give the URL or the tool call it came from;
- never fill it in from memory. "No price found" is an acceptable cell.

Other trackers of completed sales may exist for servers, CPUs, RAM and
network gear. One found in a run is used the same way: named, with its
window, labelled as not cross-checked.
