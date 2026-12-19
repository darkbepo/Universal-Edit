# 01: Update check says the right thing and respects GitHub's limit

Status: in-progress
Blocked by: None
Claimed by: Claude Code · cloud · 2026-12-19 12:35
Milestone: M8
Goals: G3, G4

- [ ] A GitHub rate limit (403/429) says GitHub is busy and waits for the reset, not "check your internet connection" (seen in beslintu's log 2026-12-16).
- [ ] The last-check time is saved when the check starts.
- [ ] apt waits for the dpkg lock; the app restarts right after an update; the downloaded .deb is deleted.
- [ ] A broken apt source isn't trusted; README has no apt steps until the repository exists.
