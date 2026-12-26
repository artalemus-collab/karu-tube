<h1 align="center">Karu-tube</h1>

<p align="center"><b>YouTube, on your terms.</b><br>Say what you want more and less of. It picks, and tells you why.</p>

<p align="center"><img src="docs/pictures/phones.png" alt="The home page, your channels and what you asked for" width="860"></p>

A YouTube home page that runs on your own computer. No endless feed built to keep you there: it follows your words, your
channels and your limits.

## What it does

- **You steer it in words.** "More woodworking and space, less news, nothing over 30 minutes."
- **Every video says why it came up**, and a slider sets how far from your habits it may wander.
- **Limits that hold:** a daily limit, a bedtime, and no Shorts if you don't want them.
- **Bring your past.** Import your subscriptions and history from Google Takeout, and delete them again in one tap.
- **A profile each**, for everyone at home.
- **Sponsor segments are skipped**, and a summary tells you what's in a video before you spend 40 minutes on it.
- **No Google account and no API key.** New videos come from the channels' public feeds. They play in YouTube's own player, and nothing is downloaded.

<p align="center"><img src="docs/pictures/wide.jpg" alt="Videos picked for you, each with its reason" width="860"></p>

## The Android app

The same pages, plus what a page can't do on a phone: full screen that turns sideways, sound that goes on in the background, and
Share from any other app to open a video here. [Get it on your phone](docs/ANDROID.md).

## Start

You need Linux, Python 3.11 or newer, and [Ollama](https://ollama.com). It runs without a graphics card.

```bash
ollama pull nomic-embed-text
ollama pull gemma4:e2b

git clone https://github.com/artalemus-collab/karu-tube.git
cd karu-tube
./install.sh
cd server && ../venv/bin/uvicorn app:app --host 127.0.0.1 --port 8720 --no-proxy-headers
```

Open <http://127.0.0.1:8720>, paste the key from `data/token`, add a channel, and tell it what you want more of. To start it
with the computer: `./install.sh service`.

The people who get a profile, and the time zone, are in `config.json`. The first name is you.

## Next

- **Connect a phone, or someone else:** You → Connect a phone gives a 6-digit code.
- **Use it away from home:** [docs/INTERNET.md](docs/INTERNET.md)
- **Videos stop coming in:** YouTube changes often: `venv/bin/pip install -U yt-dlp` is the first thing to try.

## The Karu family

Three projects. Each works alone, and they get on well together.

- **Karu-tube**, this one.
- [**Karu Music**](https://github.com/artalemus-collab/karu-music): your own songs, in an app you'll like using.
- [**Karu**](https://github.com/artalemus-collab/karu-assistant): a talking house assistant with a living dashboard. With Karu-tube next to it, it opens in a window there.

## Thanks

[yt-dlp](https://github.com/yt-dlp/yt-dlp) reads the channels, [Ollama](https://ollama.com) understands the sentences,
and the people of [SponsorBlock](https://sponsor.ajay.app) mark the segments (their data is CC BY-NC-SA 4.0).

Karu-tube is not made or endorsed by YouTube or Google. The channels and videos in the pictures are made up.

## Licence

[GNU AGPL 3.0](LICENSE). Use it, change it, share it. If you run a changed version for other people, share your changes with them too.
