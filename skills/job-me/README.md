# job-me

Bring a job description and get a recommendation based on the work you want to do. You can try it with one posting before setting up a tracker or running a search.

[Download job-me.zip](https://github.com/clea-mahoney/clea-skills/raw/main/downloads/job-me.zip) · [Read the instructions](SKILL.md)

## Try one job in a chat

1. Choose how to open the skill.
   - **Skills uploader** · Upload `job-me.zip` directly and enable the skill.
   - **Regular chat** · Unzip `job-me.zip` and open the `job-me` folder. Attach `SKILL.md` and `references/criteria-template.md` to a new chat, or paste the contents of both files.
2. Send this prompt.

   > Run job-me. Ask me what I liked and disliked in past jobs, where I can work, and how I want to track jobs. I’ll paste one job description. Use a Markdown table for now.

3. Answer the setup questions, then paste a posting. Try this example if you’re looking for a role designing training and want to avoid sales quotas.

   > Customer Education Lead. Remote within Canada. Coach sales reps on quota attainment 90% of the time and design customer courses 10% of the time. Three years of education experience required. French preferred.

4. Check the scorecard. It should flag the sales duties, treat French as optional and label the posting **Unverified** until someone checks the employer’s application page.

Save your criteria for your next chat. For a wider search, ask for roles at specific companies. Live checks require web access. You decide what to apply for.

## Optional Python scanner

Use this if you want to check several companies at once. You’ll need Python 3, internet access and a local copy of the unzipped folder. The scanner uses the Python standard library.

1. Ask your AI to replace the example row in `companies.csv` with verified public job board URLs for your target companies. Keep the header. Ask it to adapt `config.json` to your titles, locations, pay and work eligibility. The default remote search assumes US eligibility.
2. Open a terminal in the folder containing `SKILL.md`. Run these commands. On Windows, use `py -3` in place of `python3`.

   ```sh
   python3 scripts/scan.py
   python3 scripts/build_board.py
   ```

3. Open `board.html` in your browser. Check `last_scan_report.json` for failed boards. For new recommendations, use only `new_match_urls` from the latest run with status `new` in `matches.csv`.
4. Edit the status in `matches.csv` and rerun the second command. Use `apply` for a job you plan to apply for and `applied` once you submit. `closed` moves it out of active applications. `skip (reason)` hides it.

Keep your personal criteria, watchlist, scan results, tracker and board private.

[Back to all skills](../../README.md#the-skills)
