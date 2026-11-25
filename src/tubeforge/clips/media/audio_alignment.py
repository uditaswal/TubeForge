"""Read-only alignment experiment; never mutates a timeline or source cache."""
from __future__ import annotations

import numpy as np


def estimate_start(reference, section, expected_seconds, *, sample_rate=16000, search_seconds=20.0):
    """Recommend a start only when three distinctive waveform matches agree.

    PCM is normalized mono on a shared sample clock. expected_seconds is relative
    to reference[0], so callers can decode only a bounded source neighborhood.
    Evidence thresholds are conservative; this function does no media I/O.
    """
    expected=float(expected_seconds)
    result={'expected_seconds':expected,'start_seconds':expected,'accepted':False,'probes':[]}
    def keep(reason):
        result['reason']=reason
        return result
    full=np.asarray(reference,dtype=np.float64)
    part=np.asarray(section,dtype=np.float64)
    if (full.ndim!=1 or part.ndim!=1 or not np.isfinite(expected) or expected<0
            or not np.isfinite(sample_rate) or sample_rate<1 or int(sample_rate)!=sample_rate
            or not np.isfinite(search_seconds) or search_seconds<=0
            or not np.all(np.isfinite(full)) or not np.all(np.isfinite(part))):
        raise ValueError('alignment requires finite mono audio and a valid search range')
    n=int(2*sample_rate)
    if len(part)<6*sample_rate or len(full)<len(part):return keep('insufficient-audio')
    for offset in [0,(len(part)-n)//2,len(part)-n]:
        needle=part[offset:offset+n].copy()
        needle-=needle.mean()
        power=float(np.dot(needle,needle))
        if power/n<1e-8:return keep('silent-or-constant-audio')
        low=max(0,int((expected-search_seconds)*sample_rate)+offset)
        high=min(len(full),int((expected+search_seconds)*sample_rate)+offset+n)
        hay=full[low:high]
        if len(hay)<n:return keep('insufficient-reference-coverage')
        size=1<<(len(hay)+n-2).bit_length()
        convolution=np.fft.irfft(np.fft.rfft(hay,size)*np.fft.rfft(needle[::-1],size),size)
        dots=convolution[n-1:len(hay)]
        sums=np.r_[0,np.cumsum(hay)]
        squares=np.r_[0,np.cumsum(hay*hay)]
        energy=np.maximum(0,squares[n:]-squares[:-n]-(sums[n:]-sums[:-n])**2/n)
        scores=dots/np.sqrt(np.maximum(energy*power,1e-30))
        peak=int(np.argmax(scores));score=float(scores[peak])
        others=scores.copy();radius=max(1,int(.1*sample_rate))
        others[max(0,peak-radius):peak+radius+1]=-1
        second=float(np.max(others))
        found=(low+peak-offset)/sample_rate
        result['probes'].append({'section_seconds':offset/sample_rate,'start_seconds':found,
                                 'correlation':score,'peak_margin':score-second})
        if score<.85:return keep('weak-match')
        if score-second<.08:return keep('ambiguous-match')
        if peak<sample_rate/30 or len(scores)-1-peak<sample_rate/30:
            return keep('match-at-search-boundary')
    positions=[p['start_seconds'] for p in result['probes']]
    if max(positions)-min(positions)>1/30:return keep('inconsistent-anchors')
    measured=float(np.median(positions))
    result.update(accepted=True,start_seconds=measured,delta_seconds=measured-expected,
                  reason='aligned' if abs(measured-expected)<=1/30 else 'confident-shift')
    return result
