// Kept so the deck stays installable. No fetch handler on purpose: requests skip the worker entirely
// instead of waking it for every poll. (Registering this version replaces the old one that had a handler.)
