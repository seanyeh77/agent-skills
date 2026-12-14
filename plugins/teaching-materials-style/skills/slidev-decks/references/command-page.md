# Copying commands

- Every finished command line in a terminal shows a small copy icon (no text button) only while the pointer is over that line; it copies the command without the prompt and briefly turns into a check mark. Never show it in presenter or print/export mode.
- Clicking the icon must not take keyboard focus (tabindex -1, prevent focus on mousedown, blur afterwards), so arrow keys and space keep navigating the deck.
- Publish a command list page next to the deck (for example `commands.html`), generated from the slides' terminal commands at build time so it never drifts: grouped by section and slide title, each command with the same copy icon, commands run inside a container marked as such, demo-only and error slides left out, full files (Dockerfile, compose.yaml) at the end. It reads well at phone width with long commands wrapping. Give its address on the first hands-on slide.
