# Job Finder user guide

## Just looking? Try the demo

Double-click **`Try the demo.bat`** (or run `python -m app --demo`). It opens on port 8766 with a fictional CV and made-up jobs. Searches return sample results without going online, and your real data isn't touched.

## Start it

On Windows, double-click **`Start Job Finder.bat`**. It opens the app in your browser at http://127.0.0.1:8765.

- The first start takes a minute or two while it installs what it needs. It needs **Python 3.10 or newer** ([python.org/downloads](https://www.python.org/downloads/); tick "Add python.exe to PATH" when installing).
- Keep the black window open while you use the app. Close it to stop the app.
- After an update, just start it again: the new copy closes the old one (unless that one is in the middle of a search).

## First-time setup (Profile & CV)

1. **Your CV**: drop in your CV (PDF, Word or text). The app picks up the skills listed in it. With a Claude API key, it also suggests job titles and fills in your experience.
2. **The jobs you want**:
   - **Job titles: any of these**: a job needs to match at least one, e.g. *Developer* or *Security*. *Software* and *IT* cover their whole field: *Software* also accepts titles like "Full-Stack Developer", and *IT* accepts "Cybersecurity Analyst". Use **Words to skip** for the ones you don't want.
   - **Must be in every title: all of these** (optional): words every job title must contain, e.g. *Intern*. With the examples above, the app searches for "Developer Intern" and "Security Intern" and keeps only titles that have *Intern* plus *Developer* or *Security*. Put *Developer* and *Intern* both here to require both. Use `/` for either word: *Developer / Analyst*. Words for student jobs count as one: *Intern* also accepts *Co-op*, *Coop*, *Student*, *Stage* and *Stagiaire*.
   - **Your skills**, used to score each job.
   - **Experience** in years and months.
   - **Words to skip** in titles (e.g. "Senior" also skips "Sr.").
3. **Where and pay**: your city and country, search radius, on-site/remote, and your minimum pay.
4. **Where to search**: which job sites to use, plus any company career pages you want checked directly.
5. **Claude API key** (optional): only needed for automatic CV reading and tailoring inside the app. Without one, you tailor with your Claude subscription using **Copy for Claude**. Get a key at [console.anthropic.com](https://console.anthropic.com/settings/keys). It's stored only in the `.env` file in the app folder.

Everything saves automatically.

## Finding jobs

Pick a period (**last 24 hours**, **last week**, **last month** or **since last search**) and click **Find jobs**. While it runs, **Cancel search** stops it straight away and keeps the jobs found so far. A cancelled search doesn't count as your "last search".

Each job gets a **match score** out of 100, from how closely its title matches what you're looking for and how many of your skills its description mentions.

Jobs are **filtered out** (hidden, but one click away under *Show filtered out*) when they:

- pay below your minimum,
- have a title containing one of your skip words, or missing a must-have word,
- have an unrelated title (a general title like "Engineering Intern" is kept if the start of its description mentions your job titles at least 3 times),
- ask for more than 2 years of experience beyond yours (1–2 years beyond is flagged instead),
- came from the remote search but aren't actually remote (job sites' remote filters also return office jobs elsewhere), or
- are older than the period.

Jobs you haven't seen in an earlier search are marked **NEW**, and a job posted on several sites is listed once.

Click a job in the list (or use the ↑ ↓ keys) to see its details on the right. Use **☆ Save** to keep a job for later, **✓ I applied** once you've sent your application, and **Hide** to dismiss it.

**Start fresh** (next to the search button) deletes your past searches and the jobs found so far, so the next search starts on a clean sheet. You can keep *My applications* and your tailored CVs. Your profile and CV aren't touched.

## My applications

Saved jobs and jobs you applied to are listed under **My applications**, grouped by stage: *Saved*, *Applied*, *Interview*, *Offer* and *Rejected*.

- **Change the stage** with the buttons in a job's details. Any move is allowed, so you can correct a mistake.
- **The timeline** under the buttons shows when each change was made. It uses the day you click, so update a job when something happens. Jobs saved with an older version have no date for that first step.
- **The numbers at the top** count every job you applied to. *Replied* means the company answered in any way: an interview, an offer or a rejection.
- **Remove** takes a job off the list. If you add it again, its timeline continues, unless you used *Start fresh* in between.

A job keeps its stage when a later search finds it again.

## Tailoring your CV

There are two ways. Both follow the same rules and give the same kind of result.

### With your Claude subscription (no API key)

1. Click **Copy for Claude** on a job, or tick up to 5 jobs and click **Copy for Claude** in the bar at the bottom. The app copies one message containing your CV, the job posting(s) and the tailoring instructions.
2. Open [claude.ai](https://claude.ai/new) or the Claude app, start a new chat, and paste (Ctrl+V).
3. Claude replies with a fit score, what matches, gaps, what it changed, and the tailored CV for each job. Paste the CV into Word, or ask Claude for a .docx file.

This uses your Pro/Max plan's normal usage. Nothing extra is billed.

### Automatically, with an API key

Click **Tailor automatically** on a job, or tick several jobs and use the bar at the bottom. API usage is billed separately from a Claude subscription (roughly 10–20 US cents per tailored CV with the default model). For each job you get a fit score, what matches, gaps to consider, what was changed, and the tailored CV as **Word (.docx)** or a printable page you can save as PDF.

The tailoring only reorders, rewords and emphasises what's already in your CV. It never invents jobs, dates, qualifications or skills. Requirements you don't show are listed as gaps for you to decide about. Read each CV before you send it.

## Where it searches

| Source | Notes |
|---|---|
| Indeed, LinkedIn, Glassdoor | On by default. |
| ZipRecruiter | USA and Canada only. |
| Google Jobs | Picks up postings from company career sites (Workday, iCIMS, Taleo…), but Google often blocks it, so it's off by default. |
| Bayt, Naukri, HelloWork, BDJobs | Regional sites: Middle East, India, France, Bangladesh. |
| Company career pages | Paste links to companies' **Workday**, **Greenhouse**, **Lever** or **Ashby** career pages, e.g. `https://company.wd5.myworkdayjobs.com/Careers`. |

Job sites sometimes limit automated searches. If one reports a problem (shown above the results), try again later or lower *Results per site*. Some sites' terms of use restrict automated access, so keep this to personal use and modest result counts.

## Your data

- Everything stays on your computer in `data/jobfinder.db` (profile, search history, jobs seen, tailored CVs).
- Job sites only receive your search terms and location.
- Your CV is sent to the Claude API only when you use **Read my CV with AI** or **Tailor automatically**. **Copy for Claude** sends nothing itself; it only puts the message on your clipboard.

## Settings (`.env` file)

| Setting | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Your Claude API key (the app writes this for you). |
| `CLAUDE_MODEL` | `claude-opus-5-5` | Which Claude model reads and tailors your CV. |
| `CLAUDE_EFFORT` | `medium` | How much the model thinks: `low`, `medium` or `high`. |
| `JOBFINDER_PORT` | `8765` | The port the app runs on. |

If you keep the folder somewhere with a very long path, some components can fail to load. The `.bat` launcher avoids this by putting its Python environment in `%LOCALAPPDATA%\JobFinder`.
