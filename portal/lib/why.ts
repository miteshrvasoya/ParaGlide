/** What each reason a command failed means, and what a customer can do about it. */
export const WHY: Record<string, [string, string]> = {
  not_understood: ["Not understood", "No screen or report matched what was said. Add the screen, question or action to your app's description."],
  unable: ["Nothing in your app for it", "AirHail told the person it can't do that. If people ask for it often, add a screen or action for it."],
  app_error: ["Your app couldn't do it", "Your app answered with an error, or didn't have what was asked for. Check the action's handler."],
  model_down: ["Language model unavailable", "The model was busy or unreachable. This is on AirHail's side; tell your AirHail contact if it keeps happening."],
  confused: ["Unusable answer from the model", "AirHail's model gave an answer it couldn't use. Rare; tell your AirHail contact if it repeats."],
  gave_up: ["Took too many steps", "Describe that screen or action to AirHail, so it needs fewer steps."],
  server_error: ["Error in the voice server", "An error on AirHail's side. Tell your AirHail contact."],
  too_many: ["Too many commands at once", "One person went over the limit per minute."],
  too_long: ["Command too long", "More than 1,000 characters."],
  speech_busy: ["Speech recognition was full", "Too many people spoke at once. Tell your AirHail contact if it repeats."],
  misheard: ["Misheard", "AirHail asked “Did you say…?” and the person said no. Give AirHail your customers' and products' names (vocabulary) to help."],
  speech_failed: ["Speech couldn't be turned into text", "A problem on AirHail's side. Tell your AirHail contact."],
  paused: ["Voice was switched off", "Voice was switched off for your app, so commands were refused."],
  over_limit: ["Monthly limit reached", "Your app used all the voice commands in its plan for the month."],
};
export const why = (reason: string): [string, string] => WHY[reason] || ["Other", ""];

export const KINDS: Record<string, string> = {
  screen: "Screen", query: "Question", action: "Action", task: "Task", search: "Search", page: "Working on a page",
};
export const PATHS: Record<string, [string, string]> = {
  fast: ["Instant", "matched without a language model"],
  memory: ["Remembered", "worked before, run without the model"],
  model: ["Language model", "worked out by the model"],
};
export const thing = (x: { kind: string; target: string }) => x.target ? x.target
  : ({ screen: "Other screens, found in the menu", search: "Searches", page: "Filling in and pressing things on a page" } as Record<string, string>)[x.kind] || KINDS[x.kind] || "–";
