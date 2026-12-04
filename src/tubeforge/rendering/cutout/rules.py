"""Constants shared by the picture checks and the writer's prompt. No imports: the Codex host runner's interpreter has no numpy or Pillow, and it builds the prompt."""
LONG_SCENE_WARN, LONG_SCENE_ERROR = 26, 34     # words in one scene (about 9 and 12 s) with nothing changing on screen
ART_BRIEF_PREFIX = "ART_BRIEF:"                # a request note the application adds: the stored art, lifted into the trusted part of the prompt
MAX_BRIEF_CHARS = 6000
