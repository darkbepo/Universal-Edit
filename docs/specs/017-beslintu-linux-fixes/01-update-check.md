# 01: Update check says the right thing and respects GitHub's limit

Status: done
Blocked by: None
Milestone: M8
Goals: G3, G4

- [x] A GitHub rate limit (403/429) says GitHub is busy and waits for the reset, not "check your internet connection" (seen in beslintu's log 2026-12-16).
- [x] The last-check time is saved when the check starts.
- [x] apt waits for the dpkg lock; the app restarts right after an update; the downloaded .deb is deleted.
- [x] A broken apt source isn't trusted; README has no apt steps until the repository exists.
