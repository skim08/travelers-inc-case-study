# Running a small business's AI system: Travelers Inc

I started Travelers Incorporated, a family vacation-rental business. We trade owned timeshare weeks for high-demand resort weeks, mostly in Hawaii, and rent them to travelers through [travelersincorporated.com](https://travelersincorporated.com).

I did the initial work and planning, designed the project, and decided what to automate. My dad, Dan Kim, implemented the automation I asked for. This repo explains how the resulting AI-assisted system works, what I've done most recently, and includes one tool I added along the way.

> **About the commit history.** Much of the implementation was done on Dan's computer and accounts, so the production repositories show his name. They are private, so this repo holds the write-up plus code I added myself.

---

## The system

```mermaid
flowchart LR
    subgraph Render["Render (cloud)"]
        W["Inventory monitor<br/>Python worker, every ~20 min"]
        DB[("SQLite<br/>680+ listings,<br/>100k+ sightings")]
        B["Brain<br/>daily learning cycle"]
        S["Website + admin<br/>Python, EN / JA / KO"]
    end
    X["Exchange platform<br/>(family membership)"] --> W
    W --> DB --> B
    W -- "availability alerts,<br/>daily heartbeat" --> E["Family email"]
    B -- "daily report<br/>(only what changed)" --> E
    E -- "replies become<br/>'human intel'" --> B
    C["Coach<br/>Claude scheduled task, web research"] <-- "JSON over email" --> B
    S -- "bookings" --> P["Stripe"]
    S -- "visitor chat" --> H["Claude Haiku"]
    DB -. "nightly backup" .-> G["GitHub branch"]
```

| Part | What it does |
|---|---|
| **Inventory monitor** | Checks the exchange platform about every 20 minutes, around the clock. It records every week it can see and how long each one stays listed, then emails the family when a valuable week appears. |
| **Brain** | A daily cycle that *learns* from that data instead of summarising it. See the next section. |
| **Coach** | A Claude scheduled task that reads a daily JSON "packet" from the brain, researches outside news (for example the exchange company's member numbers, hurricanes, airline capacity) and emails back new hypotheses. |
| **Website** | Listings in three languages, Stripe bookings, an AI concierge chat, and an admin app my mom uses every day for listings, inquiries and pricing. |

### The brain's key idea: the data decides, not the AI

I designed the brain around one rule: the AI may propose ideas, but only data can prove them. Dan implemented it. Every belief the brain holds carries a **SQL test**, one read-only query that returns one number and an expectation such as `>= 0.6`. Code re-runs the tests, and *code*, not the language model, promotes or refutes beliefs:

| Level | Requirement |
|---|---|
| observation | new belief |
| pattern | ≥ 3 confirmations, confidence ≥ 0.70 |
| theorem | ≥ 8 confirmations, confidence ≥ 0.85, must have a data test |
| law | ≥ 20 confirmations, confidence ≥ 0.95, must have a data test |
| refuted | ≥ 4 tests and confidence < 0.30 |

Confidence is `(confirmations + 1) / (tests + 2)`. A test counts at most once a week, only when the measured value actually moved, and never during a data outage. The brain also makes dated predictions that are scored automatically, which keeps it honest: its current hit rate is 25%.

It found that about 45% of new listings first appear between 9 and 11 PM Pacific, which changed when the family checks for inventory. It also correctly caught itself when "peak weeks vanish in 3.3 hours" turned out to be an artifact of how listings were timestamped.

Cost control: the AI step runs only when something changed, with Opus once a week and Sonnet otherwise, under a hard monthly budget cap. In practice that's about $0.08–0.22 a day.

---

## Recent work (November 2026)

### 1. Took on day-to-day operation of the automation (Nov 2)
- Checked the live system against its documentation and confirmed it was healthy: 120 of 120 searches succeeding, nightly backups current.
- Found two changes the documentation hadn't caught up with: a new email sender address, and features still being added. I set up my own access to the code and hosting and agreed a pause on parallel code changes so the two of us wouldn't overwrite each other.

### 2. Security audit (Nov 4)
I scanned both production repositories, including their full git history. That turned up **three credentials committed in the past**: a payment-provider secret key and two AI API keys. One was inside a Word document, where ordinary text search misses it. The files had been deleted, but git history keeps every old version, so deleting them doesn't make the keys safe. Rotating them does.
- Reported each key by its last four characters only, so the account owner could match it against the provider dashboard without the full key being copied anywhere.
- Removed the remaining key file and blocked those file names in `.gitignore`.
- Found that the website's pre-commit safety check **was silently skipped on macOS**, because the hook file had lost its executable bit. Fixed it.
- Added a secret scan to the website's deploy check, so a new key can't be committed through the hook again.
- Found a hard-coded fallback admin password in the website server and removed its line from the README. The code fix (login fails closed if the password setting is missing) is ready on a branch. It ships once I've confirmed the production password setting exists, so the admin app my mom relies on can't lock her out.

### 3. Traced the AI coach's email path
After the sender change, the brain sends its packet to the coach and expects the coach's reply in **the same inbox**. The brain only accepts coach email that passes SPF/DKIM checks, and email an account sends to itself may not carry those results. If it doesn't, the brain would silently ignore every coach update. I documented the risk and a one-run test before re-enabling the coach.

### 4. Found two silent failures in production logs (Nov 4)
Neither one crashed anything or sent an alert, so nobody had noticed.
- **The admin app's Messages tab had been failing since at least Oct 30.** The website created its database tables only when the database file was brand new, so a table added to the code later never reached the live database. I made the table setup run on every start (it only adds missing tables, so existing data is untouched), added a regression test that reproduces the old database, and deployed it.
- **The scraper's daily flight-price collection had failed every day since at least Oct 27.** The code writes columns the table doesn't have. Fixing it means changing the scraper's database, so the plan is to back it up first and migrate it carefully rather than patch it live.

---

## `secret_scan.py`

A dependency-free scanner I wrote for this audit with Claude Code, and now part of the website's deploy check.

```bash
python secret_scan.py                  # files tracked right now
python secret_scan.py --history        # every line ever committed, on all branches
python secret_scan.py --repo ../other  # another repo
```

- Detects Stripe, Anthropic, OpenAI, GitHub, AWS, Google and Slack keys, plus private-key blocks.
- Reads **inside .docx / .xlsx / .pptx** files, since they're zip archives of XML.
- **Never prints a secret.** It shows only the prefix and last 4 characters (for example `sk_live_...Ab12`) and a fingerprint hash.
- Once a key has been rotated, add its fingerprint to `.secretscan-allow`. The scan then passes, while the history still shows the key was there.
- Exits 0 when clean, 1 when it finds something, 2 when it can't run, so it works in hooks and CI.

Tests use temporary git repos and fake keys assembled at runtime, so the test file never trips the scanner:

```bash
python -m unittest discover -s tests
```

---

## What's next
- Get the leaked keys rotated by the account owner and confirm they're no longer used.
- Back up the scraper database, then migrate the flight-price table so that collection works again.
- Run the coach once, confirm its reply passes the brain's sender check, then turn it back on.
- Turn on text-message alerts to my mom's phone for each new website inquiry.
- Add CI so the deploy check also runs on GitHub, not only on whoever's laptop commits.

---

*Built with [Claude Code](https://claude.com/claude-code). I direct the work, review every change, and make the calls on what ships.*
