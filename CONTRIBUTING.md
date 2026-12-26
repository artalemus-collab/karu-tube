# Contributing

Thanks for looking. Small, focused changes are the easiest to take.

- **Something broken?** Open an issue with what you did, what happened, and the lines from
  `journalctl -u karu-tube -n 50`. Take out names, addresses and keys first.
- **A change:** add or adjust a test beside it and run `tests/run.sh`. Each test file is a plain script you can also run alone.
- **Style:** short, plain Python and JavaScript. No new dependency without a good reason, no build step.
- **Nothing personal in the code.** Names, places and addresses come from `config.json`, secrets from `data/`.
- Changes are shared under the same licence as Karu, AGPL 3.0.
