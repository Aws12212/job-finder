# Evaluation: how well does the matching work?

Job sites return a lot of noise. This folder measures how well Job Finder's filters separate the jobs worth looking at from the rest, using a real search and hand-made labels, and what each matching rule contributes.

## The data

- **Search:** one real search for student software/IT roles near Ottawa, ON, plus remote jobs in Canada: "Software intern" and "IT intern" on Indeed, LinkedIn and Glassdoor, last month. **257 jobs** after de-duplication.
- **Labels** ([`labels.csv`](labels.csv)): every job was reviewed by reading its title, location and description, and marked **relevant** if it is:
  1. a student role (internship, co-op, student position, *stage*),
  2. in software or IT, meaning the main work is writing, testing or running software or IT systems (hardware and chip-validation roles don't count),
  3. in the Ottawa area (including Kanata and Gatineau) or genuinely remote and open to someone in Ontario, and
  4. not asking for far more experience than a student has.

  **54 of 257** are relevant. Borderline calls are explained in the `reason` column, e.g. "Engineering Intern" postings that are really cloud-software internships, or remote internships open only to University of Waterloo students. The labels were made independently of the app's rules. They were drafted with an AI assistant and checked against the postings, and a second reviewer would make them stronger.
- **Settings** ([`profile.json`](profile.json)): titles *Software* or *IT*, must-have word *Intern*, Ottawa within 25 miles plus remote, 1 year of experience, skip *Senior*.

The postings themselves aren't in the repository (they're third-party text). `snapshot.py` copies them from your own search history into `eval/data/`, which git ignores.

## Results

These tables show the rules as they were for this evaluation, before the changes [made after the second one](#what-was-changed-afterwards).

**Precision:** of the jobs shown, the share that are relevant. **Recall:** of the relevant jobs, the share that are shown. **F1** combines the two. **Top 10 precision:** relevant jobs among the 10 highest-scored.

### Settings

|  | Jobs shown | Relevant shown | Precision | Recall | F1 | Top 10 precision |
|---|---:|---:|---:|---:|---:|---:|
| Everything the sites returned | 257 | 54 | 21% | 100% | 0.35 | 20% |
| Job Finder, must-have word: Intern | 28 | 26 | 93% | 48% | 0.63 | 80% |
| Job Finder, must-have word: Intern / Co-op | 40 | 38 | 95% | 70% | 0.81 | 80% |
| ... plus titles Developer, Firmware, Linux, Security | 50 | 47 | 94% | 87% | 0.90 | 80% |

Only one job in five that the sites return is relevant. Job Finder shows a short list in which 19 out of 20 are. Adding *Co-op* as an alternative to *Intern* matters a lot in Canada, and four more titles bring recall to 87%.

### What each matching rule is worth

Each row switches one rule off (settings: *Intern / Co-op*).

|  | Jobs shown | Relevant shown | Precision | Recall | F1 | Top 10 precision |
|---|---:|---:|---:|---:|---:|---:|
| All rules | 40 | 38 | 95% | 70% | 0.81 | 80% |
| Without the remote check | 42 | 38 | 90% | 70% | 0.79 | 80% |
| Without whole-word matching | 44 | 39 | 89% | 72% | 0.80 | 70% |
| Without the experience filter | 40 | 38 | 95% | 70% | 0.81 | 80% |
| Without the Sr./SW abbreviations | 40 | 38 | 95% | 70% | 0.81 | 80% |
| Without the description check for general titles | 24 | 22 | 92% | 41% | 0.56 | 80% |
| Without any of these rules | 29 | 22 | 76% | 41% | 0.53 | 70% |

- **Description check for general titles** is the biggest win. Titles like "Engineering Intern" or "Cloud Engineer Intern" don't say *Software*, so they now get a second chance if the first 3,000 characters of the description mention your titles at least 3 times. Short acronyms such as *IT* only count in capitals, so the word "it" doesn't match. This rule was added *because* of this evaluation: recall went from 41% to 70% while precision went *up*. Its gain held across every setting tried on this search (F1 0.73–0.81), but not on new jobs: see [the second evaluation](#the-second-evaluation).
- **Remote check** and **whole-word matching** each keep 2–3 irrelevant jobs out (office jobs in Toronto; "Intern" matching inside "International"). Whole-word matching also hides one relevant job that the old substring bug let through by accident: "IT" inside "Security" in "Information Security Analyst Co-op".
- **Experience filter** and **Sr./SW abbreviations** make no difference on this search: student postings rarely ask for many years or say "Sr.". They matter for other searches, and have unit tests.

### What's still missed

With *Intern / Co-op*, 16 relevant jobs are hidden. 14 have titles without *Software* or *IT* and too few mentions in the description, e.g. "Linux Intern" and "Intern Developer, Back End Technologies"; broader titles fix most of these. The other 2 are a French title ("Stage d'été", summer internship) and "Service Router Test Student", which use neither *Intern* nor *Co-op*. Two jobs are wrongly shown: remote internships restricted to University of Waterloo students, which no rule can know.

## Limitations

- One search, 257 jobs, one person's criteria. The description-check thresholds were chosen on this same data, so these numbers are optimistic. [The second evaluation](#the-second-evaluation) found a much lower recall.
- Some ads are counted twice: at least 12 of the 257 rows repeat a job in the same city under a slightly different company name ("Aptiv" and "Aptiv plc"), 8 of them relevant. `eval.evaluate` also prints the results with each job counted once.
- The labels encode one reading of "relevant", and the borderline calls are listed in the `reason` column.

## The second evaluation

The first 257 jobs can't show how well the rules do on jobs they weren't tuned on. The second evaluation can, as long as it's done fairly:

- **New jobs only.** Jobs from the first evaluation are left out, and an ad found twice counts once.
- **A random sample** of up to 200 (this search had 169 new jobs), so it isn't picked to look good.
- **Blind labels.** A person labels the jobs by reading them, in random order. The page never shows what the app thinks, and it hides the results until the last answer.
- **AI labels are kept apart.** The person labelled the first 37 of the 169 jobs. An AI assistant then labelled all 169 without looking at the person's answers or the app's verdicts, but it had worked on the app and knew its rules, so its labels may lean towards them. They're in their own file, [`labels-second-ai.csv`](labels-second-ai.csv). The person's labels are the main result; the report shows the combined numbers separately, with how often the two agreed.
- **Frozen rules.** A fingerprint of the matching rules is stored with the sample, and the report warns if they were changed since.
- **How sure it is.** The results come with a 95% interval, because a sample this small can only narrow it down so far.

### Results of the second evaluation

**Recall was far lower than in the first evaluation: about 20% instead of 70%.** The list stayed short, but most relevant jobs were hidden. Even the top of the 95% interval is below the bottom of the first evaluation's (57% to 81%), so bad luck with the sample doesn't explain it.

| | Jobs | Relevant | Shown | Relevant shown | Precision (95% interval) | Recall (95% interval) |
|---|---:|---:|---:|---:|---:|---:|
| **Labelled by the person** | 37 | 10 | 3 | 2 | 67% (21–94%) | **20% (6–51%)** |
| Person, plus the AI for the other 132 | 169 | 22 | 7 | 5 | 71% (36–92%) | 23% (10–43%) |
| ... with the four titles the first evaluation recommended | 169 | 22 | 10 | 8 | 80% (49–94%) | 36% (20–57%) |

**Why it dropped**

- **The description check didn't carry over.** It was the biggest win on the first search (recall 41% to 70%), and its threshold was chosen there. Here it found no extra relevant job and let one chip-evaluation internship through. Descriptions of clear software jobs often never say *Software* or *IT*: "Co-op or Intern, Full-Stack Developer" doesn't once.
- **Titles without *Intern* or *Co-op*** hid 7 of the 17 missed jobs. Four are student jobs: "Summer Student", "EDC Student / New Grad Positions", its French version, and a French ad that says *stagiaire* and "coop", which the app doesn't recognise without the hyphen. The other three aren't student jobs (see below).
- **Titles outside *Software* and *IT*** hid the other 10, such as cybersecurity, full-stack, Salesforce, and analyst roles that turn out to be Python work.
- **Whole-word matching** kept two irrelevant jobs out, but also hid two relevant ones that the old bug let through by accident, because the letters "it" are inside "Cybersecurity" and "Quality".

**How far to trust this**

- **The person labelled only 37 jobs**, so the intervals are wide. With 3 and 7 jobs shown, precision can't be judged at all.
- **The labellers didn't agree well.** On the 37 jobs both labelled, they first gave the same answer on 25 (68%, Cohen's kappa 0.22). The person then rechecked the 12 others, knowing the AI disagreed, and changed 6. The first answers are kept in [`labels-second-first-pass.csv`](labels-second-first-pass.csv).
- **"Relevant" is still read more broadly here.** Three jobs the person kept aren't student jobs, which the app is set to look for. Leaving them out gives a recall of 29% (2 of 7), so they don't explain the drop. The person also counted an internship only for University of Waterloo students as relevant; the AI, and the first evaluation, didn't.
- **Repeated ads.** A few appear twice under different companies or places, so they count twice.
- LinkedIn refused some requests during this search, so it has fewer jobs than usual.

### What was changed afterwards

Two rules were added to fix the causes above:

- **Other words for student jobs.** A must-have word such as *Intern* is also met by *Co-op*, *Coop*, *Student*, *Stage*, *Stagiaire* or *étudiant*, but not by titles like "Student Services Advisor" or "Stage Manager".
- **Titles from the same field.** *Software* also accepts titles such as "Full-Stack Developer" and "Firmware Engineer", and *IT* accepts "Cybersecurity Analyst" and "Service Desk". Precise titles like *Software Developer* stay precise.

**These numbers are not a test**, because the rules were written after seeing these jobs. They only show that the fixes do what they should:

| Second search, 169 jobs (person's labels plus the AI's) | Shown | Relevant shown | Precision | Recall |
|---|---:|---:|---:|---:|
| Before | 7 | 5 | 71% | 23% |
| Only the student words | 8 | 6 | 75% | 27% |
| Only the fields | 10 | 8 | 80% | 36% |
| **Both** | 11 | 9 | 82% | 41% |

On the person's 37 jobs alone, recall went from 20% to 30% (3 of 10). On the first search, going by titles only, 41 of the 54 relevant jobs now match instead of 22, and 3 more irrelevant ones do, all in other cities.

The word lists come from common job titles, not from the exact ads that were missed. Words like "Digital" or "Technology" would have raised these numbers further, but nothing says they'd help elsewhere, which is the mistake the description check made.

**What's still missed:** jobs whose titles don't say what they are, such as "Summer Student - Digital Transformation Division" and "Business Analyst Co-Op - AI, Python & Automation", and jobs without a description.

Whether the new rules really work is what the third evaluation tests.

## The third evaluation

**On jobs from another city, the improved rules found 73% of the relevant jobs, against 55% with the old ones, and 45 of the 46 jobs shown were relevant.** The rules were committed before the search was run and weren't changed afterwards. **The labels are an AI's, not a person's**, so this is weaker evidence than the numbers suggest.

The search used the same settings as before, but for Toronto. Of 233 jobs, 32 were repeats and 57 were ads from the earlier evaluations, also when they were posted for another city. The other **144** were all labelled, 62 of them relevant.

| | Shown | Relevant shown | Precision (95% interval) | Recall (95% interval) |
|---|---:|---:|---:|---:|
| Old rules | 35 | 34 | 97% (85–99%) | 55% (43–67%) |
| Only the student words added | 40 | 39 | 98% | 63% |
| Only the fields added | 39 | 38 | 97% | 61% |
| **New rules** | 46 | 45 | **98%** (89–100%) | **73%** (60–82%) |

**What it shows**

- **Both new rules help on jobs they weren't written for.** Together they found 11 more relevant jobs and lost none.
- **The gain is probably closer to 10 points than 18.** 6 of the 11 new finds are from one employer, RBC, whose ads say "Summer Student". Counting each employer once, recall goes from 62% to 73%. Resampling employers instead of jobs puts the gain anywhere between 2 and 34 points.
- **The description check helps a little after all:** it found 2 relevant jobs here (recall 69% without it).
- **What's still missed** are 17 jobs. Most have titles from fields the lists don't cover, such as "AI Engineer Intern", "Database Analyst" and "Tech Intern". Three don't use any student word, such as "Summer Technology/Developer".

**How far to trust this**

- **Only an AI labelled these jobs** ([`labels-third-ai.csv`](labels-third-ai.csv)), and the same AI helped write the rules. It labelled every job before running the app on any of them, but it knew the rules. In the second evaluation it agreed with a person on only 68% of jobs.
- **22 of the 144 were close calls**, marked in the `reason` column. If every one had gone the other way, recall would be 79%, and 61% with the old rules. Without them it would be 90%, and 69%. The improvement stays in every case, but the exact recall depends on the labels.
- **Toronto isn't Ottawa.** The old rules found 55% here and about 20% there, probably because big employers use standard titles. So 73% can't be compared with the second evaluation's 41%, only with the 55% on the same jobs.
- LinkedIn refused some requests again, so it has fewer jobs than usual.

A person labelling some of these jobs (`python -m eval.label --third`) would make this much stronger.

## Doing one yourself

1. In Job Finder, search for the same kind of jobs as the first time (titles *Software* and *IT*, must-have *Intern / Co-op*, Ottawa and remote) over the **last month**.
2. Run `python -m eval.label`, or double-click `Label jobs.bat` on Windows. Press **R** for relevant, **N** for not relevant, **S** to decide later and **←** to go back. Every answer is saved, so you can stop and continue another time.
3. After the last job, click **Show the results**, or run `python -m eval.evaluate --second`.

For the third evaluation, add `--third` to each command.

The person's labels go to `labels-second.csv` (or `labels-third.csv`) and the details of the sample to `second.json` (or `third.json`). Both belong in the repository, whatever the result is. To look at some jobs again, open the page with their numbers: `http://127.0.0.1:8767/?recheck=8,10`.

## Run it

```bash
python -m eval.snapshot            # copy your latest search into eval/data/
python -m eval.evaluate            # the tables above
python -m eval.evaluate --details  # which jobs are missed or wrongly shown
```

For the second and third, see above.
