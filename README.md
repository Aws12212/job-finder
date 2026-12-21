# Job Finder

A job-search assistant that runs on your own computer. It searches **Indeed, LinkedIn, Glassdoor** and companies' own career sites (**Workday, Greenhouse, Lever, Ashby**) in one go, scores every posting against your CV and preferences, and helps you tailor your CV for the jobs worth applying to. It never applies on your behalf.

**Its matching is measured, not assumed.** On the search the rules were tuned on, 19 out of 20 jobs shown were relevant and 70% of the relevant ones were found. A second, blind test on new jobs found only about 20% of them. After fixing the causes, a third test in another city found 73%, against 55% with the old rules ([evaluation](#evaluation)).

![Find jobs: matching jobs on the left, the selected job's details and fit on the right](docs/screenshots/find-jobs.png)

## Try it

```bash
pip install -r requirements.txt
python -m app --demo
```

The demo opens with a fictional candidate and made-up jobs. Searches return sample results without going online, and it never touches real data. On Windows, double-click **`Try the demo.bat`**.

## Features

- **One search, many sites.** Queries several job boards and company career pages in parallel, and lists a job posted on several sites only once.
- **Any period.** Last 24 hours, last week, last month, or *since your last search*, with new jobs marked **NEW**.
- **Precise title rules.** Titles you'd take (*Software* or *IT*) plus words every title must contain (*Intern / Co-op*), combined into the right search queries. Other words for the same thing count too (*Student* for *Intern*, *Full-Stack Developer* for *Software*), and general titles like "Engineering Intern" get a second look at the description.
- **A match score you can read.** Each job shows which of your skills it mentions and what else was checked: experience, pay against your minimum, location. Anything filtered out says why and is one click away.
- **Location you can trust.** Jobs near your city within your radius, plus remote jobs that are *actually* remote (see [engineering notes](#engineering-notes)).
- **Honest CV tailoring.** Rewrites your CV for a posting using only facts from your CV, lists the gaps instead of inventing them, and exports Word or PDF. Works through the Claude API, or with a Claude subscription via a ready-to-paste message.
- **Application tracker.** Follow each job from saved to applied, interview, offer or rejected. Every change is logged with its date, so each job has a timeline, and the page shows how many applications got a reply.
- **Comfortable to use.** Split view with keyboard navigation, cancellable searches, and "start fresh".

![My applications: jobs grouped by stage, with the selected job's stage and timeline](docs/screenshots/applications.png)

| Tailored CV with fit summary | Profile and preferences |
|---|---|
| ![Tailored CV](docs/screenshots/tailored-cv.png) | ![Profile](docs/screenshots/profile.png) |

## Evaluation

How well do the filters work? All 257 jobs from a real search (student software/IT roles near Ottawa, plus remote) were labelled relevant or not, independently of the app's rules ([method](eval/README.md#the-data)), and compared with what the app shows. Precision is the share of shown jobs that are relevant; recall is the share of relevant jobs that are shown.

| | Jobs shown | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Everything the sites returned | 257 | 21% | 100% | 0.35 |
| Job Finder without the rules in the engineering notes | 29 | 76% | 41% | 0.53 |
| **Job Finder** (*Intern / Co-op*) | 40 | **95%** | **70%** | **0.81** |
| ... with four more titles | 50 | 94% | 87% | 0.90 |

**Does it hold up on new jobs? Not yet.** Some rules were tuned on those 257 jobs, so a second evaluation used a random sample of new ones, labelled without seeing the app's verdict:

| | Jobs | Shown | Precision | Recall (95% interval) |
|---|---:|---:|---:|---:|
| Labelled by a person | 37 | 3 | 67% | **20%** (6–51%) |
| Plus an AI's labels for the rest | 169 | 7 | 71% | 23% (10–43%) |

The app still showed a short list, but hid most of the relevant jobs: titles that say neither *Intern* nor *Co-op*, such as "Summer Student", and titles outside *Software* and *IT*, such as "Full-Stack Developer". The sample is small and the labellers often disagreed, so the exact numbers are uncertain, but the drop is too big to be chance. [What went wrong and how far to trust it](eval/README.md#results-of-the-second-evaluation).

**What changed since:** words for student jobs now count as one (*Student* or *Stagiaire* for *Intern*), and *Software* and *IT* accept titles from their whole field. On the same 169 jobs, recall went from 23% to 41% and precision from 71% to 82%. That's progress, not proof, because the fixes were written after seeing those jobs.

**So a third evaluation tested them on 144 new jobs from Toronto**, with the rules frozen before the search:

| | Shown | Precision | Recall (95% interval) |
|---|---:|---:|---:|
| Old rules | 35 | 97% | 55% (43–67%) |
| **New rules** | 46 | **98%** | **73%** (60–82%) |

The improvement held up, but these labels were made by an AI that also helped write the rules, and over half of the newly found jobs come from one employer. Counting each employer once, recall rises by about 10 points instead of 18. [Details and caveats](eval/README.md#the-third-evaluation).

The evaluation also measures each rule on its own. The biggest single gain on the first search was a second look at the description for general titles, which lifted recall from 41% to 70%. On the new jobs it made no difference, a sign that it was fitted too closely to the first search. Full method, ablations, what's still missed, and limitations are in [`eval/`](eval/README.md).

## How it works

```mermaid
flowchart LR
    P[Profile and CV] --> Q[Search queries]
    Q --> B[Job boards<br/>Indeed, LinkedIn, Glassdoor]
    Q --> C[Company career pages<br/>Workday, Greenhouse, Lever, Ashby]
    B --> M[Merge and de-duplicate]
    C --> M
    M --> DB[(SQLite)]
    DB --> S[Score and filter<br/>title, skills, experience, pay, location]
    S --> UI[Web page<br/>list and details]
    UI --> T[Tailor CV<br/>Claude]
    T --> W[Word or PDF]
```

- **Backend:** Python, FastAPI, SQLite. Searches run in a background thread that the page polls for progress. Job boards are queried through [JobSpy](https://github.com/speedyapply/JobSpy), company career pages through their public job feeds.
- **Frontend:** plain HTML, CSS and JavaScript, no build step.
- **AI:** the Claude API with structured outputs (a typed CV schema) and prompt caching of the CV across postings.
- **Quality:** 206 automated tests (pytest), linting (Ruff), and an evaluation against hand-labelled data, with tests and linting run on Windows and Linux by GitHub Actions on every push.

## Getting started

**Windows:** double-click `Start Job Finder.bat`. It sets up its own Python environment on first run and opens the app at http://127.0.0.1:8765.

**Any platform:**

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app
```

Then add your CV and preferences under **Profile & CV**, and search. The [user guide](docs/user-guide.md) explains every option. An API key is optional: copy `.env.example` to `.env` and add `ANTHROPIC_API_KEY` for automatic CV reading and tailoring.

## Running the tests

```bash
pip install -r requirements-dev.txt
pytest          # 206 tests, about 10 seconds, no network needed
ruff check .
```

The job sites are replaced by fakes in the tests, so they run offline and never depend on a live site.

## Engineering notes

Some of the problems that came up while building this, and how they were solved:

- **Job sites' "remote" filter isn't reliable.** Asking LinkedIn for remote jobs in Canada also returned office jobs in Toronto, Vancouver and Calgary, and they were all being shown as remote. Remote results are now verified against the site's own flag, the location and title, and clear statements in the description ("fully remote", *télétravail complet*, "Work location: Remote"). A role described as hybrid or in-office wins over company boilerplate such as "the flexibility to work remotely".
- **Word matching needs word boundaries.** "Intern" matched "International" and "IT" matched "Cybersecurity". Titles are now matched as whole words, accepting plurals and "-ship" (Internship) and common abbreviations (Sr., SW).
- **General titles hide good jobs.** "Engineering Intern" or "Cloud Engineer Intern" don't say *Software*, so they were filtered out. Now, if the first 3,000 characters of the description mention your titles at least 3 times, the job counts as a partial match. Short acronyms like *IT* only count in capitals, because otherwise the word "it" matches everywhere, a trap the evaluation caught.
- **Job ads don't use your words.** A blind test showed the app hid "Summer Student" for not saying *Intern*, and "Full-Stack Developer" for not saying *Software*. Must-have words for student jobs now stand for each other, and a broad title covers its field. The look-alikes are the hard part: "Student Services Advisor", "Stage Manager" and "Business Developer" are kept out, and the profile page lists what else each word accepts.
- **Measure, don't guess.** Every matching rule can be switched off in the [evaluation](eval/README.md) to see what it's worth. Two rules turned out to make no difference, and the one that looked best on the first search didn't help on new jobs. The write-up says so.
- **The same job on several sites.** Each posting gets an id from its normalised title, company and city, so "Toronto, ON" and "Toronto, Ontario, Canada" are recognised as the same job and their details merged.
- **Long-running work in a web app.** A search can take a minute, so it runs in the background and the page polls for progress. Cancelling takes effect within half a second, using a `threading.Event` checked between `concurrent.futures.wait(..., FIRST_COMPLETED)` calls. Searches cut off by closing the app are marked *interrupted* on the next start, and the page resumes a search at most once, which fixed a bug where it flickered between states.
- **A log instead of a column.** A job's current stage is one value, which can't say when you applied or whether a rejected application ever reached an interview. Stage changes are therefore also added to a log that is never edited, written in the same transaction as the stage itself so the two can't disagree. The reply rate goes by the current stage, so a wrong click that's corrected afterwards doesn't count as a reply.
- **Safe updates.** Starting the app while an old copy is running asks the old copy to shut down, but never while it's in the middle of a search, and the page warns when the running program is older than the page.
- **From one user to many, for the public demo.** The app is built for one person on their own computer. Online, a small layer around it ([`app/hosted.py`](app/hosted.py)) gives every browser its own copy of the sample database, named by a random id in a cookie. A context variable carries that choice through each request into the threads that serve it, including background searches, so the rest of the code didn't have to change. Only listed requests get through, and the server has no scraping, HTTP or AI library installed, so it can't contact a job site even by mistake.
- **Untrusted text.** Job descriptions are scraped from the web, so the page builds DOM nodes from them (including a small Markdown renderer) and never inserts them as HTML.
- **Honest AI output.** The tailoring prompt forbids inventing employers, dates, skills or metrics, keeps job titles and dates unchanged, and returns unmet requirements as a separate list of gaps.

## Project structure

```
app/
  main.py            web API (FastAPI)
  search.py          background searches: progress, cancelling, merging
  matching.py        scoring and filters: titles, skills, experience, pay, location
  tracker.py         application stages and reply rate
  ai.py              Claude: CV reading, tailoring, Copy for Claude message
  demo.py            demo mode: sample data and offline searches
  hosted.py          the public demo: a separate copy per visitor, limits
  db.py              SQLite storage
  cv_reader.py       PDF / Word / text CV reading
  cv_export.py       Word and printable CV export
  sources/           job boards (JobSpy) and company career pages
static/              the web page (HTML, CSS, JavaScript)
eval/                evaluation: labels, settings, scripts, results and a labelling page
tests/               pytest suite
docs/                user guide and screenshots
```

## Privacy and responsible use

Everything runs locally. Your profile, CV and search history stay in `data/` on your computer (and out of git). Job sites receive only search terms and a location. Your CV goes to the Claude API only when you use the AI features.

Some job sites' terms restrict automated access. This is a personal tool: keep result counts modest and don't run it as a public service.

## Roadmap

- Matching by meaning, not just keywords (local embeddings), measured with the same evaluation
- Scheduled searches with notifications for strong new matches
- A person's labels for the third evaluation, which only an AI has labelled so far

## Acknowledgements

Built with the help of [Claude Code](https://claude.com/claude-code). Job board access via [JobSpy](https://github.com/speedyapply/JobSpy).

## License

[MIT](LICENSE)
