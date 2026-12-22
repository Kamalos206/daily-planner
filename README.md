# Daily Plan Decider

A daily planner for people with regular daytime schedules. You list your tasks and fixed commitments, and it suggests when to do each one, aiming to put demanding work in your best focus hours. It learns those hours from your ratings.

## What it does

- Plans flexible tasks around classes and appointments, with breaks between them.
- Takes into account deadlines, priority, preferred time of day and fatigue from long hard work.
- Splits long tasks into sessions (hard: up to 2 hours each, light: up to 3).
- Suggests peak hours once you have rated some hard tasks.
- Optionally (with a Gemini API key) reads a description of your day, applies changes you ask for in words and explains the plan.

## How to use it

1. Set your wake, bed and peak hours.
2. Add your tasks and commitments, then press **Plan my day**.
3. Press **Save this plan for feedback**, then rate your hard tasks in the **Feedback** tab.

## Limitations

- **One day at a time.** There is no weekly view, calendar sync or reminders.
- **No night schedules.** The day cannot run past midnight. A 00:00 bedtime is fine.
- **Commitments must end by 23:59.**
- **The plan is a good suggestion, not a guaranteed best one.** The planner searches many options, not every possible one.
- **Not everything may fit.** Tasks can be left out of a full day, and deadlines can be missed. Check the plan.
- **Learning is simple.** It only uses your ratings of hard tasks, by hour. A few ratings say little, and it sometimes suggests new hours to try them out.
- **One user per installation.** Ratings are saved on the computer running the app, and everyone using it shares them.
- **AI can make mistakes.** Review what it understood before using it. It needs internet and is subject to Google's limits.

## Privacy

With AI features on, your descriptions and plan details are sent to Google's Gemini API. Avoid typing anything sensitive. Without a key, the AI features are off.

## Run

| What | Command |
|---|---|
| Web app | `pip install -r requirements.txt`, then `streamlit run app.py` |
| Terminal version | `python main.py` (rate later with `python main.py feedback`) |
| Evaluation | `python evaluate.py 100` |
| Tests | `pip install pytest`, then `python -m pytest` |

## Set up the Gemini API key (optional)

1. Sign in to [Google AI Studio](https://aistudio.google.com/apikey) and create an API key.
2. **Web app:** open "Gemini API key (optional)" in the sidebar, paste the key and press Enter. Do this again after restarting the app.

Or set it as an environment variable, which the terminal version needs. Then run the app in the same terminal.

| System | Command |
|---|---|
| Windows PowerShell | `$env:GEMINI_API_KEY="your-key-here"` |
| Windows Command Prompt | `set GEMINI_API_KEY=your-key-here` |
| macOS / Linux | `export GEMINI_API_KEY="your-key-here"` |

This lasts until you close the terminal. To test the connection, run `python check_gemini.py`.

Keep your key private. Never put it in the code, this file or a zip you share.
# daily-planner
