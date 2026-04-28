# Reddit Gym Scraper

A lightweight Python scraper that pulls qualitative research data from Reddit's `r/Millennials` subreddit on the topic of gym-going behavior. Uses Reddit's public JSON endpoints — **no API keys, OAuth, or credentials required**.

Built as part of qualitative research into gym-going habits and motivations among millennials.

## What it does

- Searches `r/Millennials` for posts mentioning "gym"
- Pulls up to 1,000 top posts of all time
- Recursively extracts all threaded comments for each post
- Outputs two CSVs: `posts.csv` and `comments.csv`

## Setup

Requires Python 3.8+ and one dependency:

```bash
pip install requests
```

## Usage

```bash
python reddit_scraper.py
```

Output files land in the `data/` folder.

## Configuration

Edit the constants at the top of `reddit_scraper.py` to scrape different subreddits or topics:

```python
SUBREDDIT   = "Millennials"
QUERY       = "gym"
SORT        = "top"          # relevance | top | new | hot
TIME_FILTER = "all"          # hour | day | week | month | year | all
MAX_POSTS   = 1000
```

## Sample output

A sample of scraped posts is included at `data/posts.csv` (196 KB, ~1000 rows). The full comments file is excluded from the repo to respect Reddit user privacy.

## Notes

- Uses only Reddit's public JSON endpoints (`reddit.com/r/SUBREDDIT/search.json`)
- Includes rate limiting to be respectful to Reddit's servers
- User-Agent identifies the scraper as research-focused
