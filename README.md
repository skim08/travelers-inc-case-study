# Running a small business's AI system: Travelers Inc

Travelers Incorporated is my family's vacation-rental business, family-run since 2008. We trade owned timeshare weeks for high-demand resort weeks, mostly in Hawaii, and rent them to travelers through **[travelersincorporated.com](https://travelersincorporated.com)**.

In 2026 I started the project to run it with software and AI: the inventory monitor, the AI "brain" and the new website. I did the initial work and planning, designed the system, and decided what to automate. My dad, Dan Kim, implemented much of the original automation to my specs. Since November I've been building and running it myself. This repo explains how it works and what I built, and includes one tool I wrote.

> **About the commit history.** The production code lives in two private repositories under my dad's GitHub account. I often work from his computer because its internet is faster, so commits made there show his name, including those for the November features below that I built. The inventory monitor's first commit (March 17, 2026) was made from my own GitHub account, [serenakimkim](https://github.com/serenakimkim). This repo is the public write-up, plus code I can share.

---

## At a glance

| | |
|---|---|
| Live website | 3 languages (English, Japanese, Korean), 200+ generated pages, Stripe bookings, AI concierge, daily admin app |
| Website code | ~20,500 lines of Python, **138 automated tests**, deploy blocked if any check fails |
| Inventory monitor | ~18,300 lines of Python, runs about every 25 minutes around the clock; 680+ resort weeks and 100,000+ sightings recorded |
| AI cost | about $0.08–0.22 a day, under a hard monthly cap |
| What I built in November | 6 features, ~6,500 lines, 64 tests, 6 Japanese guides, plus a security audit (below) |

### Where the code lives

| Part | Repository |
|---|---|
| Website, admin app, opportunity map, Guests, social autopilot, spreadsheet sync | private production repo #1 |
| Inventory monitor, brain, coach packet, trade desk | private production repo #2 |
| This write-up, `secret_scan.py` and its tests | this repo (public) |

The production repos stay private because they hold the business's exchange-account automation and guest-data handling. This page covers both.

### Timeline

| When | Milestone |
|---|---|
| Mar 17, 2026 | Inventory monitor goes live on Render |
| Mar 18 | First version of the brain: a tiered knowledge base and a daily intelligence email |
| Mar 22 | Website v1.0 |
| Apr 4 | Outcome tracking: the brain starts testing and disconfirming its own beliefs |
| Apr 25 | Intel engine v2: scheduled Claude research runs feed the brain, and the database is backed up to GitHub daily |
| Oct 2026 | Brain v3: every belief needs a SQL data test; code, not the AI, promotes or refutes |
| Nov 2026 | The six features and the security audit below |

---

## The system

```mermaid
flowchart LR
    subgraph Render["Render (cloud)"]
        W["Inventory monitor<br/>every ~25 min"]
        DB[("SQLite<br/>680+ weeks,<br/>100k+ sightings")]
        B["Brain<br/>daily learning cycle"]
        S["Website + admin app<br/>EN / JA / KO"]
        O["Opportunity map<br/>rebuilt nightly"]
    end
    X["Exchange platform<br/>(family membership)"] --> W
    W --> DB --> B
    M["Public rental markets"] --> O
    B -- "how often each resort<br/>appears, how long it lasts" --> O
    O --> S
    W -- "availability alerts" --> E["Family email"]
    B -- "daily report<br/>(only what changed)" --> E
    E -- "replies become<br/>'human intel'" --> B
    C["Coach<br/>Claude scheduled task"] <-- "JSON over email" --> B
    S -- "bookings" --> P["Stripe"]
    S -- "visitor chat" --> H["Claude Haiku"]
    S -- "queued posts" --> SM["Facebook · Instagram<br/>Threads · Bluesky"]
```

| Part | What it does |
|---|---|
| **Inventory monitor** | Watches the exchange platform around the clock, records every week it can see and how long each one stays listed, and emails the family when a valuable week appears. |
| **Brain** | A daily cycle that *learns* from that data instead of summarising it (next section). |
| **Coach** | A Claude scheduled task that reads the brain's daily packet, researches outside news (the exchange company's member numbers, hurricanes, airline capacity) and emails back new hypotheses. |
| **Website** | Listings in three languages, Stripe bookings, an AI concierge, and the admin app my mom uses every day for weeks, inquiries, guests and pricing. |
| **Opportunity map** | Which weeks at which resorts are worth trading into, ranked by expected rent (built in November, below). |

### The brain's key idea: the data decides, not the AI

I designed the brain around one rule: the AI may propose ideas, but only data can prove them. Every belief it holds carries a **SQL test**, a read-only query that returns one number and an expectation such as `>= 0.6`. Code re-runs the tests, and *code*, not the language model, promotes or refutes beliefs:

| Level | Requirement |
|---|---|
| observation | new belief |
| pattern | ≥ 3 confirmations, confidence ≥ 0.70 |
| theorem | ≥ 8 confirmations, confidence ≥ 0.85, must have a data test |
| law | ≥ 20 confirmations, confidence ≥ 0.95, must have a data test |
| refuted | ≥ 4 tests and confidence < 0.30 |

Confidence is `(confirmations + 1) / (tests + 2)`. A test counts at most once a week, only when the measured value actually moved, and never during a data outage. The brain also makes dated predictions that are scored automatically, which keeps it honest: its hit rate is 25%.

It found that about 45% of new listings first appear between 9 and 11 PM Pacific, which changed when the family checks for inventory. It also caught itself when "peak weeks vanish in 3.3 hours" turned out to be an artifact of how listings were timestamped.

To keep costs down, the AI step runs only when something changed, using Opus once a week and Sonnet otherwise.

---

## What I built in November 2026

### 1. Opportunity map: where to trade, ranked by expected rent
*~1,000 lines, 8 tests*

The exchange decides which weeks we *can* get; the question is which ones are worth taking. The map answers it week by week for the next ~15 months.

- Reads public rental markets for every resort in the regions we trade (Hawaii, the Caribbean, Mexico and seven US states): open asking prices plus postings that flip to "rented", so realised prices build up over time.
- Combines them with the brain's data on how often each resort actually appears for our accounts, our own bookings, and a holiday calendar (Christmas, Presidents' Day, spring break, Japan's Golden Week…) so a week is valued by what's happening that year.
- **It grades itself.** Every nightly build logs the rent it expects. When those weeks later rent, the error is scored and fed back as calibration.
- Backs off automatically when a market site rate-limits it, and works with no logins or API keys.
- Shows up as a page in the admin app (phone, desktop, or PDF) and as a monthly email.

### 2. Guests tab: a CRM built around a few good notes, not mass email
*~2,300 lines, 39 tests*

My mom had years of guests in spreadsheets and email. I built her a guest list and a way to stay in touch that doesn't feel like marketing.

- Guest profiles are built from data we already keep (rented weeks, website inquiries, imported client lists), so nobody types anything twice.
- **Five notes a week, not 150 suggestions.** Each week it picks the few guests with the best odds of a reply or a rebooking: two weeks after a stay ("how was it?"), their usual month coming up, a week opening at their resort, a Hawaii local when something opens on their island, a regular we haven't heard from.
- Notes are written in my mom's own voice, taken from her real emails: short and polite, with no prices, links, discounts or urgency. **Nothing sends by itself.** She reads each note and taps Send.
- Group emails go out as individual notes from her name, spaced through the day, and anyone written to in the last three weeks is skipped. Every email has one-click unsubscribe, and offer emails carry the mailing address and Hawaii license number the law requires.
- **Guest data never touches git.** To get the 2021–2027 client list onto the server, I set up an encrypted drop: the server makes a key pair on its own disk and publishes only the public key, so a list encrypted to it (RSA-OAEP + AES-256-GCM) can pass through the repo and only the server can read it.

### 3. Social autopilot: four platforms, no AI cost on the server
*~1,000 lines, 6 tests*

- A weekly Claude run plans the posts (a daily Japanese photo post timed for Japan evenings, plus US posts) and emails the queue to the business inbox. The server picks it up and publishes on schedule.
- Bluesky posts go out through its official API, straight from the web server. The server also has official-API support for Facebook, Instagram and Threads. Until those API keys are set up, it publishes a feed of the posts that are due, and a browser publisher posts them.
- Every Sunday the server emails a digest of what went out, with likes, replies, views and new comments. The next weekly run learns from it.
- The server itself makes no AI calls, so the system adds no API charges.

### 4. Spreadsheet sync: my mom keeps her spreadsheet, the website keeps up
*~1,500 lines, 9 tests*

My mom tracks rentals in her own spreadsheet. Instead of asking her to retype every change in the admin app, I made the app read the spreadsheet.

- She can upload it in the app, or just email it from her phone. The site reads it within about 10 minutes and replies with what changed.
- Each row is matched to a website week by resort, check-in date (±1 day) and bedroom count. Rented weeks, prices, renters and reservation numbers update from the sheet.
- **Conservative by design.** A spreadsheet never deletes anything, a blank cell never un-rents a week, and when the sheet is behind the app (still showing a price the app already replaced) it keeps the app's value and says so.
- She sees a preview before anything applies, and every update can be undone field by field.

### 5. Trade desk: swap ideas from our own bookings
*~740 lines in the inventory monitor, 2 tests on the website side*

- The website now sends the monitor a daily packet of our bookings (no guest details). That lets the monitor suggest **swaps**: trading a week we hold for one the exchange just showed, when the switch is worth at least $1,000.
- Each idea is valued as expected rent × chance it rents, using our pricing, how crowded that week is, lead time and weather. The alert email shows the math, the reasons and the risks, and the system tracks whether each idea was taken, gone or expired.
- Added a wide sweep of 16 more exchange destinations every two hours. It feeds the brain and the opportunity map without flooding the family's alert emails.

### 6. Japanese-market content
- Wrote 6 Japanese guides for the site's blog in November: a resort guide, a booking-to-check-in walkthrough with an FAQ, a first-day grocery list for the full kitchen, a kids' comparison of Ko Olina and Waikiki, a three-generation trip checklist, and the lodging math with a weak yen.
- Taught the AI concierge to search in Japanese. Japanese text has no spaces between words, so it now matches on overlapping two-character chunks.

### 7. Security audit and production fixes
- **Scanned both production repos, including their full git history.** Found three credentials committed in the past (a payment-provider key and two AI API keys), one hidden inside a Word document where ordinary text search misses it. Deleting a file doesn't remove it from git history; only rotating the key with its provider does. I reported each key by its last four characters only, so the owner could match it without the full key being copied anywhere, and blocked those file names in `.gitignore`.
- **Found the website's pre-commit safety check was silently skipped on macOS** because the hook had lost its executable bit. Fixed it, and added a secret scan to the deploy check so a new key can't be committed again.
- **Replaced a hard-coded fallback admin password with a fail-closed check.** I confirmed the production setting first, so my mom couldn't be locked out of the app she uses every day.
- **Read the production logs and found two silent failures that had sent no alerts.** The admin Messages tab had been failing since at least Oct 30: the database only created its tables when the file was brand new, so a table added later never reached production. I made setup run on every start (it only adds missing tables), wrote a regression test that recreates the old database, and deployed it. The second, a daily flight-price collector writing to columns its table doesn't have, needs a database migration, so it's backup-first and next on my list.
- **Traced the AI coach's email path** after a sender change. The brain only accepts coach email that passes SPF/DKIM, and mail an account sends to itself may not carry those results, which would make the brain silently ignore every coach update. I documented the risk and a one-run test before re-enabling it.

---

## `secret_scan.py`

The dependency-free scanner I wrote for the audit, now part of the website's deploy check.

```bash
python secret_scan.py                  # files tracked right now
python secret_scan.py --history        # every line ever committed, on all branches
python secret_scan.py --repo ../other  # another repo
```

- Detects Stripe, Anthropic, OpenAI, GitHub, AWS, Google and Slack keys, plus private-key blocks.
- Reads **inside .docx / .xlsx / .pptx** files, since they're zip archives of XML.
- **Never prints a secret.** It shows only the prefix and last 4 characters (for example `sk_live_...Ab12`) plus a fingerprint hash.
- Once a key has been rotated, add its fingerprint to `.secretscan-allow`. The scan then passes, while the history still records that the key was there.
- Exits 0 when clean, 1 when it finds something, 2 when it can't run, so it works in hooks and CI.

Tests use temporary git repos and fake keys assembled at runtime, so the test file never trips the scanner:

```bash
python -m unittest discover -s tests
```

---

## What's next
- Migrate the flight-price table (backup first) so that collection works again.
- Run the coach once, confirm its reply passes the brain's sender check, then turn it back on.
- Text-message alerts to my mom's phone for each new website inquiry.
- CI, so the deploy check also runs on GitHub, not only on the machine that commits.

---

*Built with [Claude Code](https://claude.com/claude-code). I decide what to build, direct the work, review every change, and make the calls on what ships.*
