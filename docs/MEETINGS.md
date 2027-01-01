# Meetings

Send a recording in a chat, and get a transcript with names, the decisions and the tasks. Sound or video, up to 4 GB.
Nothing leaves your home: the Mac that does the work can't reach the internet while it does it.

You need a Mac with Apple silicon, 16 GB of memory or more, and Ollama with a model that fits.

```bash
brew install ffmpeg python@3.12 && ollama pull qwen3.5:9b
meetings/setup.sh 192.168.1.10          # the address of the machine that runs Jarvis
deploy/launchd/install.sh meetings
```

`setup.sh` ends with the three lines for the server's `.env`.

In **Settings**, under Meetings, add your own name and the words your work uses. They help it spell names and short forms.

Ask the people in a meeting before you record them. In many countries you have to.
