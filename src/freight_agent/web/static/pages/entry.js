"use strict";

// Keep existing workspace bookmarks working after moving the shell to /app.
if (location.hash.startsWith("#/")) {
  location.replace("/app" + location.hash);
}
