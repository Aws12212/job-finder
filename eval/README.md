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

- **Description check for general titles** is the biggest win. Titles like "Engineering Intern" or "Cloud Engineer Intern" don't say *Software*, so they now get a second chance if the first 3,000 characters of the description mention your titles at least 3 times. Short acronyms such as *IT* only count in capitals, so the word "it" doesn't match. This rule was added *because* of this evaluation: recall went from 41% to 70% while precision went *up*. Its gain held across every setting tried (F1 0.73–0.81), so it isn't a fragile fit to this data.
- **Remote check** and **whole-word matching** each keep 2–3 irrelevant jobs out (office jobs in Toronto; "Intern" matching inside "International"). Whole-word matching also hides one relevant job that the old substring bug let through by accident: "IT" inside "Security" in "Information Security Analyst Co-op".
- **Experience filter** and **Sr./SW abbreviations** make no difference on this search: student postings rarely ask for many years or say "Sr.". They matter for other searches, and have unit tests.

### What's still missed

With *Intern / Co-op*, 16 relevant jobs are hidden. 14 have titles without *Software* or *IT* and too few mentions in the description, e.g. "Linux Intern" and "Intern Developer, Back End Technologies"; broader titles fix most of these. The other 2 are a French title ("Stage d'été", summer internship) and "Service Router Test Student", which use neither *Intern* nor *Co-op*. Two jobs are wrongly shown: remote internships restricted to University of Waterloo students, which no rule can know.

## Limitations

- One search, 257 jobs, one person's criteria. The description-check thresholds were chosen on this same data, so a second labelled search would be the honest next step.
- Some ads are counted twice: at least 12 of the 257 rows repeat a job in the same city under a slightly different company name ("Aptiv" and "Aptiv plc"), 8 of them relevant. `eval.evaluate` also prints the results with each job counted once.
- The labels encode one reading of "relevant", and the borderline calls are listed in the `reason` column.

## The second evaluation

The first 257 jobs can't show how well the rules do on jobs they weren't tuned on. The second evaluation can, as long as it's done fairly:

- **New jobs only.** Jobs from the first evaluation are left out, and an ad found twice counts once.
- **A random sample** of 200, so it isn't picked to look good.
- **Blind labels.** One person labels every job by reading it. The page never shows what the app thinks, and the results stay hidden until the last answer.
- **Frozen rules.** A fingerprint of the matching rules is stored with the sample, and the report warns if they were changed since.
- **How sure it is.** The results come with a 95% interval, because 200 jobs can only narrow it down so far.

To do it:

1. In Job Finder, search for the same kind of jobs as the first time (titles *Software* and *IT*, must-have *Intern / Co-op*, Ottawa and remote) over the **last month**.
2. Run `python -m eval.label`, or double-click `Label jobs.bat` on Windows. Press **R** for relevant, **N** for not relevant, **S** to decide later and **←** to go back. Every answer is saved, so you can stop and continue another time.
3. After the last job, click **Show the results**, or run `python -m eval.evaluate --second`.

The labels go to `labels-second.csv` and the details of the sample to `second.json`. Both belong in the repository, whatever the result is.

## Run it

```bash
python -m eval.snapshot            # copy your latest search into eval/data/
python -m eval.evaluate            # the tables above
python -m eval.evaluate --details  # which jobs are missed or wrongly shown
```

For the second evaluation, see above.
