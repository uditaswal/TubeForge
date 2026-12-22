"""Story-driven music plans for the six Mahabharata Shorts (second music pass, six chosen licensed tracks).

Anchors resolve against an episode's measured times: ``0`` start, ``L3`` start of narration line 3 (zero-based), ``VE`` end of the last word, ``D`` end of audio.
``"L3-0.7"`` means 0.7 s before line 3. Every bed change sits on a line start: the outgoing segment ends 0.3 s after it and the incoming one starts 0.7 s
before it, a 1.0 s equal-power crossfade that falls in the pause before the line and the first 0.3 s of it (the bed is ducked under speech anyway).

Segment fields: ``track`` (registered id), ``src`` (source offset in seconds, or ``"cont:ID"`` to stay aligned with an earlier segment of the same track),
``start``/``end`` anchors, ``gain_db`` (relative to every segment being normalised to the same loudness), ``hpf`` (high-pass Hz, for the bass-heavy drums),
``loop`` (first 5 s of Discovery Hit looped with a crossfade). ``hits`` are Miro stomps aligned to a cue line and ``sting`` is the Curtain Rises closer
timed to peak after the last word; both are placed outside the ducked bed with a level relative to the voice.
"""
from __future__ import annotations

TRACKS = {
    'nu-flute': 'Nu Flute', 'big-drumming': 'Big Drumming', 'the-curtain-rises': 'The Curtain Rises', 'discovery-hit': 'Discovery Hit',
    'boopul-bansuri-flute-tarana-raga': 'Indian Bansuri Flute Tarana Raga Music', 'miromaxmusic-epic-drums-stomp': 'Epic Drums Stomp Percussion (No Copyright)',
}
NU, DRUM, CURTAIN, DH = 'nu-flute', 'big-drumming', 'the-curtain-rises', 'discovery-hit'
BANSURI, STOMP = 'boopul-bansuri-flute-tarana-raga', 'miromaxmusic-epic-drums-stomp'

# Nu Flute phrase starts after its pauses (measured: quiet gaps at 8.8, 16.6, 32.1, 48.1, 64.1 s); Bansuri is clean (no dropouts) between 30 s and 205 s.
PLANS = {
    1: {
        'summary': "Hook: the king's word will break if he saves his son, so a quiet Discovery Hit pulse carries the stake. The meeting with Ganga is calm bansuri. "
                   "When Ganga carries the newborn to the river a low Big Drumming march enters; the vow chosen at line 7 gets a Stomp hit, and Curtain Rises closes after the last word.",
        'segments': [
            {'id': 'a', 'role': 'stake of the promise', 'track': DH, 'loop': True, 'start': '0', 'end': 'L1+0.3', 'gain_db': -4, 'fade_in': 0.5},
            {'id': 'b', 'role': 'Ganga meets Shantanu: calm', 'track': BANSURI, 'src': 60, 'start': 'L1-0.7', 'end': 'L5+0.3', 'gain_db': 0},
            {'id': 'c', 'role': 'newborn taken: dread march', 'track': DRUM, 'src': 24, 'hpf': 140, 'start': 'L5-0.7', 'end': 'L7+0.3', 'gain_db': -5},
            {'id': 'd', 'role': 'vow chosen: drums lift', 'track': DRUM, 'src': 'cont:c', 'hpf': 140, 'start': 'L7-0.7', 'end': 'VE+0.4', 'gain_db': 1, 'fade_out': 1.2},
        ],
        'hits': [{'track': STOMP, 'at': 'L7', 'db': -7, 'why': 'Shantanu chooses the vow (impact cue)'}],
        'sting': {'track': CURTAIN, 'peak_after_ve': 1.5, 'db': -3, 'why': 'resolved closing sting after the last word'},
    },
    2: {
        'summary': "Opens on silence and a faint Discovery Hit pulse (a father watches and says nothing). Nu Flute carries the palace grief of the seven lost sons. "
                   "Big Drumming enters when the eighth son is born, a Stomp hit lands as the father within Shantanu wakes, and the closing question rides a rising Discovery Hit loop (no resolved sting; it is a cliffhanger).",
        'segments': [
            {'id': 'a', 'role': 'silent witness', 'track': DH, 'loop': True, 'start': '0', 'end': 'L2+0.3', 'gain_db': -5, 'fade_in': 1.0},
            {'id': 'b', 'role': 'grief in the palace', 'track': NU, 'src': 17.2, 'start': 'L2-0.7', 'end': 'L5+0.3', 'gain_db': 0},
            {'id': 'c', 'role': 'eighth son born: tension builds', 'track': DRUM, 'src': 40, 'hpf': 140, 'start': 'L5-0.7', 'end': 'L6+0.3', 'gain_db': -5},
            {'id': 'd', 'role': 'the father wakes', 'track': DRUM, 'src': 'cont:c', 'hpf': 140, 'start': 'L6-0.7', 'end': 'L7+0.3', 'gain_db': -1},
            {'id': 'e', 'role': 'unanswered question', 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'D', 'gain_db': -1, 'fade_in': 1.0, 'fade_out': 0.4},
        ],
        'hits': [{'track': STOMP, 'at': 'L6', 'db': -7, 'why': "the father inside Shantanu wakes (impact cue)"}],
        'sting': None,
    },
    3: {
        'summary': "Drums open on the broken vow, with a Stomp hit at the shout. Ganga's reply is bansuri, her explanation of the Vasus and the curse is Nu Flute, "
                   "the youth who blocks the river brings the drums back with a second hit, and the reunion with Devavrata returns to bansuri. A quiet Discovery Hit pulse sets up the coming condition and Curtain Rises closes.",
        'segments': [
            {'id': 'a', 'role': 'the vow is broken', 'track': DRUM, 'src': 8, 'hpf': 140, 'start': '0', 'end': 'L2+0.3', 'gain_db': -4, 'fade_in': 0.3},
            {'id': 'b', 'role': "Ganga's answer", 'track': BANSURI, 'src': 95, 'start': 'L2-0.7', 'end': 'L3+0.3', 'gain_db': 0},
            {'id': 'c', 'role': 'the Vasus and the curse: mythic', 'track': NU, 'src': 32.7, 'start': 'L3-0.7', 'end': 'L5+0.3', 'gain_db': 0},
            {'id': 'd', 'role': 'the youth stops the river: heroic', 'track': DRUM, 'src': 100, 'hpf': 140, 'start': 'L5-0.7', 'end': 'L6+0.3', 'gain_db': -3},
            {'id': 'e', 'role': 'reunion with Devavrata', 'track': BANSURI, 'src': 140, 'start': 'L6-0.7', 'end': 'L7+0.3', 'gain_db': 0},
            {'id': 'f', 'role': 'a condition is coming', 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'VE+0.2', 'gain_db': -4, 'fade_in': 1.0, 'fade_out': 0.8},
        ],
        'hits': [{'track': STOMP, 'at': 'L1', 'db': -7, 'why': 'Shantanu shouts and Ganga stops (impact cue)'},
                 {'track': STOMP, 'at': 'L5', 'db': -7, 'why': 'the divine weapon holds back the river (impact cue)'}],
        'sting': {'track': CURTAIN, 'peak_after_ve': 1.5, 'db': -3, 'why': 'resolved closing sting after the last word'},
    },
    4: {
        'summary': "A Discovery Hit pulse states the conflict. The Yamuna and the boat-girl Satyavati are pastoral bansuri. Nishadraj's condition brings in drums and a Stomp hit; "
                   "Shantanu's sorrow on the way home is Nu Flute; the closing question about how long Devavrata will not notice rides a Discovery Hit loop.",
        'segments': [
            {'id': 'a', 'role': 'the conflict stated', 'track': DH, 'loop': True, 'start': '0', 'end': 'L1+0.3', 'gain_db': -4, 'fade_in': 0.5},
            {'id': 'b', 'role': 'the Yamuna and Satyavati: pastoral', 'track': BANSURI, 'src': 130, 'start': 'L1-0.7', 'end': 'L4+0.3', 'gain_db': 0},
            {'id': 'c', 'role': "Nishadraj's condition", 'track': DRUM, 'src': 60, 'hpf': 140, 'start': 'L4-0.7', 'end': 'L5+0.3', 'gain_db': -3},
            {'id': 'd', 'role': "Shantanu's sorrow", 'track': NU, 'src': 48.7, 'start': 'L5-0.7', 'end': 'L7+0.3', 'gain_db': 0},
            {'id': 'e', 'role': 'a hidden sadness, the question', 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'D', 'gain_db': -2, 'fade_in': 1.0, 'fade_out': 0.4},
        ],
        'hits': [{'track': STOMP, 'at': 'L4', 'db': -7, 'why': "Nishadraj names his condition (impact cue)"}],
        'sting': None,
    },
    5: {
        'summary': "Father and son are Nu Flute. When Devavrata rides out with the great kshatriyas, Big Drumming marches in and builds through Nishadraj's fear; "
                   "a Stomp hit marks the public renunciation. The silence after it is bansuri; a Discovery Hit pulse carries the last fear of his future sons and Curtain Rises closes.",
        'segments': [
            {'id': 'a', 'role': 'father and son, the renounced throne', 'track': NU, 'src': 0.7, 'start': '0', 'end': 'L3+0.3', 'gain_db': 0, 'fade_in': 0.5},
            {'id': 'b', 'role': 'the kshatriyas ride out: march', 'track': DRUM, 'src': 30, 'hpf': 140, 'start': 'L3-0.7', 'end': 'L4+0.3', 'gain_db': -6},
            {'id': 'c', 'role': "Nishadraj's fear: tension rises", 'track': DRUM, 'src': 'cont:b', 'hpf': 140, 'start': 'L4-0.7', 'end': 'L5+0.3', 'gain_db': -4},
            {'id': 'd', 'role': 'the public renunciation', 'track': DRUM, 'src': 'cont:b', 'hpf': 140, 'start': 'L5-0.7', 'end': 'L6+0.3', 'gain_db': -1},
            {'id': 'e', 'role': 'stillness after the sacrifice', 'track': BANSURI, 'src': 165, 'start': 'L6-0.7', 'end': 'L7+0.3', 'gain_db': 0},
            {'id': 'f', 'role': 'fear of his future sons', 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'VE+0.2', 'gain_db': -4, 'fade_in': 1.0, 'fade_out': 0.8},
        ],
        'hits': [{'track': STOMP, 'at': 'L5', 'db': -7, 'why': 'I have given up my claim (impact cue)'}],
        'sting': {'track': CURTAIN, 'peak_after_ve': 1.5, 'db': -3, 'why': 'resolved closing sting after the last word'},
    },
    6: {
        'summary': "Drums carry the weight of the vow. A Discovery Hit pulse holds the silence just before Devavrata speaks. The heavens answer with the swell of Curtain Rises and a Stomp hit, "
                   "the naming of Bhishma is bansuri, the shadow over the succession is Nu Flute, and the closing question rides a Discovery Hit loop.",
        'segments': [
            {'id': 'a', 'role': 'the weight of the vow', 'track': DRUM, 'src': 70, 'hpf': 140, 'start': '0', 'end': 'L2+0.3', 'gain_db': -5, 'fade_in': 0.5},
            {'id': 'b', 'role': 'the silence before he speaks', 'track': DH, 'loop': True, 'start': 'L2-0.7', 'end': 'L3+0.3', 'gain_db': -4},
            {'id': 'c', 'role': 'the heavens answer', 'track': CURTAIN, 'src': 15.3, 'start': 'L3-0.7', 'end': 'L4+1.5', 'gain_db': 0, 'fade_out': 2.0},
            {'id': 'd', 'role': 'doubt gone, the boon', 'track': BANSURI, 'src': 80, 'start': 'L4-0.7', 'end': 'L6+0.3', 'gain_db': 0},
            {'id': 'e', 'role': 'the succession is in crisis', 'track': NU, 'src': 64.8, 'start': 'L6-0.7', 'end': 'L7+0.3', 'gain_db': -1},
            {'id': 'f', 'role': 'who becomes heir? the question', 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'D', 'gain_db': -2, 'fade_in': 1.0, 'fade_out': 0.4},
        ],
        'hits': [{'track': STOMP, 'at': 'L3', 'db': -7, 'why': 'flowers fall and the gods speak (impact cue)'}],
        'sting': None,
    },
    7: {
        'summary': "Bansuri carries the hope placed on Satyavati's two sons; Nu Flute mourns Shantanu. Drums march with Chitrangada's conquests, a Discovery Hit pulse marks the gandharva's challenge, "
                   "and drums with a Stomp hit land the three-year duel and his death. Nu Flute holds the funeral and the boy-king, and bansuri with a Curtain Rises sting turns toward Vichitravirya's marriage.",
        'segments': [
            {'id': 'a', 'role': 'the hope of two sons', 'track': BANSURI, 'src': 105, 'start': '0', 'end': 'L2+0.3', 'gain_db': 0, 'fade_in': 0.5},
            {'id': 'b', 'role': 'Shantanu is gone', 'track': NU, 'src': 17.2, 'start': 'L2-0.7', 'end': 'L3+0.3', 'gain_db': 0},
            {'id': 'c', 'role': "Chitrangada's conquests: march", 'track': DRUM, 'src': 12, 'hpf': 140, 'start': 'L3-0.7', 'end': 'L4+0.3', 'gain_db': -5},
            {'id': 'd', 'role': "the gandharva's challenge", 'track': DH, 'loop': True, 'start': 'L4-0.7', 'end': 'L5+0.3', 'gain_db': -3},
            {'id': 'e', 'role': 'the three-year duel and the death', 'track': DRUM, 'src': 90, 'hpf': 140, 'start': 'L5-0.7', 'end': 'L6+0.3', 'gain_db': -1},
            {'id': 'f', 'role': 'funeral and the boy-king', 'track': NU, 'src': 32.7, 'start': 'L6-0.7', 'end': 'L7+0.3', 'gain_db': -1},
            {'id': 'g', 'role': "toward Vichitravirya's marriage", 'track': BANSURI, 'src': 150, 'start': 'L7-0.7', 'end': 'VE+0.2', 'gain_db': 0, 'fade_out': 0.8},
        ],
        'hits': [{'track': STOMP, 'at': 'L5', 'db': -7, 'why': 'Chitrangada is slain (impact cue)'}],
        'sting': {'track': CURTAIN, 'peak_after_ve': 1.5, 'db': -3, 'why': 'resolved closing sting after the last word'},
    },
    8: {
        'summary': "Drums open on one chariot against a sea of kings. Bansuri is the swayamvara hall; a Discovery Hit pulse holds the moment Bhishma lifts the princesses. "
                   "Drums with a Stomp hit carry his challenge and the storm of arrows, a second hit lands on Shalya's defeat, bansuri is the calm arrival, and the closing question about Amba rides a Discovery Hit loop.",
        'segments': [
            {'id': 'a', 'role': 'one chariot against many kings', 'track': DRUM, 'src': 40, 'hpf': 140, 'start': '0', 'end': 'L1+0.3', 'gain_db': -4, 'fade_in': 0.3},
            {'id': 'b', 'role': 'the swayamvara hall', 'track': BANSURI, 'src': 120, 'start': 'L1-0.7', 'end': 'L2+0.3', 'gain_db': 0},
            {'id': 'c', 'role': 'the princesses are taken', 'track': DH, 'loop': True, 'start': 'L2-0.7', 'end': 'L3+0.3', 'gain_db': -4},
            {'id': 'd', 'role': "Bhishma's challenge", 'track': DRUM, 'src': 50, 'hpf': 140, 'start': 'L3-0.7', 'end': 'L4+0.3', 'gain_db': -3},
            {'id': 'e', 'role': 'arrows and the duel with Shalya', 'track': DRUM, 'src': 'cont:d', 'hpf': 140, 'start': 'L4-0.7', 'end': 'L6+0.3', 'gain_db': -1},
            {'id': 'f', 'role': 'the calm arrival at Hastinapura', 'track': BANSURI, 'src': 175, 'start': 'L6-0.7', 'end': 'L7+0.3', 'gain_db': 0},
            {'id': 'g', 'role': 'what Amba said: the question', 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'D', 'gain_db': -2, 'fade_in': 1.0, 'fade_out': 0.4},
        ],
        'hits': [{'track': STOMP, 'at': 'L3', 'db': -7, 'why': 'the challenge to the kings (impact cue)'},
                 {'track': STOMP, 'at': 'L5', 'db': -7, 'why': "Shalya's horses fall (impact cue)"}],
        'sting': None,
    },
    9: {
        'summary': "A Discovery Hit pulse opens on a king gone without a child. Nu Flute carries Amba's plea and Bhishma's leave for her to go, bansuri the wedding, Nu Flute again the illness and death. "
                   "A pulse marks Satyavati's urgent request, drums with a Stomp hit carry Bhishma's refusal to give up truth, and the closing question about the Kshatriya rule rides a Discovery Hit loop.",
        'segments': [
            {'id': 'a', 'role': 'a king without an heir', 'track': DH, 'loop': True, 'start': '0', 'end': 'L1+0.3', 'gain_db': -4, 'fade_in': 1.0},
            {'id': 'b', 'role': "Amba's plea and Bhishma's leave", 'track': NU, 'src': 17.2, 'start': 'L1-0.7', 'end': 'L3+0.3', 'gain_db': 0},
            {'id': 'c', 'role': 'the wedding', 'track': BANSURI, 'src': 90, 'start': 'L3-0.7', 'end': 'L4+0.3', 'gain_db': 0},
            {'id': 'd', 'role': 'illness and death', 'track': NU, 'src': 48.7, 'start': 'L4-0.7', 'end': 'L5+0.3', 'gain_db': -1},
            {'id': 'e', 'role': "Satyavati's urgent request", 'track': DH, 'loop': True, 'start': 'L5-0.7', 'end': 'L6+0.3', 'gain_db': -4},
            {'id': 'f', 'role': 'the vow of truth holds', 'track': DRUM, 'src': 130, 'hpf': 140, 'start': 'L6-0.7', 'end': 'L7+0.3', 'gain_db': -2},
            {'id': 'g', 'role': 'the old Kshatriya rule: the question', 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'D', 'gain_db': -2, 'fade_in': 1.0, 'fade_out': 0.4},
        ],
        'hits': [{'track': STOMP, 'at': 'L6', 'db': -7, 'why': 'I cannot renounce truth (impact cue)'}],
        'sting': None,
    },
    10: {
        'summary': "A Discovery Hit pulse holds the unresolved stake from the last Short. Drums with a Stomp hit carry Parashurama's anger and the destruction of the Kshatriyas, Nu Flute the grief of the widows and the Vedic rule, "
                   "bansuri the dharma of the old practice, the Dirghatamas story and Bhishma's proposal, and the closing question about Satyavati's secret rides a Discovery Hit loop.",
        'segments': [
            {'id': 'a', 'role': 'the unresolved stake', 'track': DH, 'loop': True, 'start': '0', 'end': 'L1+0.3', 'gain_db': -4, 'fade_in': 1.0},
            {'id': 'b', 'role': "Parashurama's anger", 'track': DRUM, 'src': 40, 'hpf': 140, 'start': 'L1-0.7', 'end': 'L2+0.3', 'gain_db': -3},
            {'id': 'c', 'role': 'the widows and the Vedic rule', 'track': NU, 'src': 17.2, 'start': 'L2-0.7', 'end': 'L4+0.3', 'gain_db': 0},
            {'id': 'd', 'role': 'dharma, Dirghatamas and the proposal', 'track': BANSURI, 'src': 90, 'start': 'L4-0.7', 'end': 'L7+0.3', 'gain_db': 0},
            {'id': 'e', 'role': "Satyavati's secret: the question", 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'D', 'gain_db': -2, 'fade_in': 1.0, 'fade_out': 0.4},
        ],
        'hits': [{'track': STOMP, 'at': 'L1', 'db': -7, 'why': 'Parashurama destroys the Kshatriyas (boom cue)'}],
        'sting': None,
    },
    11: {
        'summary': "A Discovery Hit pulse opens on Satyavati's quiet revelation to Bhishma. Nu Flute carries the Yamuna ferry and Parashara's mist, "
                   "bansuri the boon of fragrance and Vyasa's birth on the river island, drums with a Stomp hit mark Vyasa's instant arrival in Hastinapura, "
                   "and the closing question about what happens when the queens see him rides a Discovery Hit loop.",
        'segments': [
            {'id': 'a', 'role': "Satyavati's hidden past", 'track': DH, 'loop': True, 'start': '0', 'end': 'L1+0.3', 'gain_db': -4, 'fade_in': 1.0},
            {'id': 'b', 'role': 'Yamuna boat and Parashara mist', 'track': NU, 'src': 17.2, 'start': 'L1-0.7', 'end': 'L3+0.3', 'gain_db': 0},
            {'id': 'c', 'role': 'boon of fragrance and island birth of Vyasa', 'track': BANSURI, 'src': 90, 'start': 'L3-0.7', 'end': 'L6+0.3', 'gain_db': 0},
            {'id': 'd', 'role': 'Vyasa appears in Hastinapura', 'track': DRUM, 'src': 40, 'hpf': 140, 'start': 'L6-0.7', 'end': 'L7+0.3', 'gain_db': -2},
            {'id': 'e', 'role': 'the queens await Vyasa: the question', 'track': DH, 'loop': True, 'start': 'L7-0.7', 'end': 'D', 'gain_db': -2, 'fade_in': 1.0, 'fade_out': 0.4},
        ],
        'hits': [{'track': STOMP, 'at': 'L6', 'db': -7, 'why': 'Maharshi Vyasa appears at Satyavati calling him (impact cue)'}],
        'sting': None,
    },
}
