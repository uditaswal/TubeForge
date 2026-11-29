// Plan beats for this render: scene number -> [{at_word, action, text?}]. Empty for the original reel (scenes fall back to the words
// they always used); the kahani pipeline replaces this module with the plan's beats (see kahani/hyperframes_renderer.py).
export type PlanBeat = {at_word: string; action: string; text?: string};
const beats: Record<string, PlanBeat[]> = {};
export default beats;
