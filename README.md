# year-wrap

A year-in-review card from your own data, made on your own machine: one file
that you obtained yourself in, one looping GIF out. It logs in to nothing,
posts nothing and uses no AI.

**Official website: <https://year-wrap.github.io>**, with an example of each
card and a step-by-step guide.

## Install

You need Python 3.15.

```sh
pip install year-wrap
```

## Usage

```sh
# GitHub: a script saves your data with the GitHub CLI.
year-wrap github-script | sh -s -- profile 2026
year-wrap github-profile github-profile-2026.json

year-wrap github-script | sh -s -- repository OWNER/NAME 2026
year-wrap github-repository github-repository-OWNER-NAME-2026.json

# LinkedIn: press "Export" in your content analytics.
year-wrap linkedin-profile "AggregateAnalytics_Jane Doe_2026-01-01_2026-12-31.xlsx"
year-wrap linkedin-page page-content.xlsx --name "Your Page"
```

The GIF is written to `output/`. Every command lists its options with `--help`.

In a checkout of this repository, keep your data files in `input/`: git ignores
that directory, so they cannot be committed by accident.

## License

MIT, see [LICENSE](LICENSE). This project is not affiliated with, endorsed by
or connected to GitHub or LinkedIn.
