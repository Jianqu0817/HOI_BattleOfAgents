"""Strict, offline alignment for opt-in expressive MiniMax rows.

Punctuation and documented performance tokens are not spoken lexical content.
Numerals are compared by value; every other letter must match. Each canonical
character retains its original span, including many-to-one numeral spellings.
No edit-distance guesses or duration-proportional timing are used.
"""
import math
import re
import unicodedata

PERFORMANCE = re.compile(r'<#(?:\d+(?:\.\d+)?)#>|\((?:chuckle|breath|clear-throat|laughs|sighs|coughs|pant|groans?|sniffs?|gasps?|yawn|humming|sneezes|cry|lip-smacking|emm)\)', re.I)
NUMBERS = re.compile(r'[0-9零〇一二两三四五六七八九十百千万亿]+')
DIGITS = dict(zip('零〇一二两三四五六七八九', (0,0,1,2,2,3,4,5,6,7,8,9)))
UNITS = {'十':10, '百':100, '千':1000, '万':10000, '亿':100000000}


def strip_tags(text):
    """Remove supported performance tokens for a display-only draft."""
    return re.sub(r'\s+', ' ', PERFORMANCE.sub('', text)).strip()


def number_value(text):
    if not any(c in UNITS for c in text):
        return ''.join(str(DIGITS.get(c, c)) for c in text)
    total = section = digit = 0
    for ch in text:
        if ch not in UNITS:
            digit = digit * 10 + int(DIGITS.get(ch, ch))
        elif UNITS[ch] < 10000:
            section += (digit or 1) * UNITS[ch]; digit = 0
        else:
            section += digit
            if ch == '亿':
                total = (total + section) * UNITS[ch]
            else:
                total += section * UNITS[ch]
            section = digit = 0
    return str(total + section + digit)


def canonical(text):
    """Return lexical characters and their spans in the untouched input."""
    masked = list(text)
    for match in PERFORMANCE.finditer(text):
        masked[match.start():match.end()] = ' ' * (match.end()-match.start())
    clean = ''.join(masked)
    # Unknown angle/parenthesized ASCII annotations should be corrected, not read.
    if re.search(r'<[^>]*>|\([A-Za-z][A-Za-z -]*\)', clean):
        raise ValueError('Unsupported expressive performance token')
    chars, spans = [], []
    i = 0
    while i < len(clean):
        match = NUMBERS.match(clean, i)
        if match:
            value = number_value(match.group())
            chars.extend(value); spans.extend([(i, match.end())] * len(value)); i = match.end()
        else:
            ch = unicodedata.normalize('NFKC', clean[i]).casefold()
            for c in ch:
                if c.isalnum(): chars.append(c); spans.append((i, i+1))
            i += 1
    return ''.join(chars), spans


def require_match(left, right, context):
    if left != right:
        i = next((i for i,(a,b) in enumerate(zip(left,right)) if a != b), min(len(left),len(right)))
        raise ValueError(f'{context}: lexical alignment coverage failed at {i}: {left[max(0,i-8):i+16]!r} != {right[max(0,i-8):i+16]!r}')


def validate_text(display, spoken):
    left, _ = canonical(display); right, _ = canonical(spoken)
    if not left: raise ValueError('Expressive subtitles need lexical text')
    require_match(left, right, 'display/spoken')


def native_source_words(subtitles):
    """Coalesce phonetic slices of one source word, within its segment only.

    MiniMax can trim segment-edge whitespace, so global text_begin is not
    always the string origin. The first word's source offset anchors the
    segment's own retained text; every following source slice is checked.
    """
    result=[]
    for segment in subtitles:
        words=segment.get('timestamped_words',[])
        if not words:continue
        has_offsets=any('word_begin' in w or 'word_end' in w for w in words)
        groups={}
        if has_offsets:
            text=segment.get('text')
            if not isinstance(text,str):raise ValueError('Native offset validation needs segment text')
            first=words[0];start=first.get('word_begin')
            if type(start) is not int:raise ValueError('Invalid native word offsets')
            leading=len(text)-len(text.lstrip())
            origin=start-leading
            if not text[leading:].startswith(first['word']):
                raise ValueError('Native first word does not match segment source text')
        for word in words:
            begin,end=float(word['time_begin']),float(word['time_end'])
            if not math.isfinite(begin+end) or begin<0 or end<begin:
                raise ValueError('Invalid native word timestamp')
            if not has_offsets:
                result.append(word);continue
            a,b=word.get('word_begin'),word.get('word_end')
            if (type(a) is not int or type(b) is not int or a<0 or b<=a
                    or a-origin<0 or b-origin>len(text) or text[a-origin:b-origin]!=word['word']):
                raise ValueError('Native word offset/source text mismatch')
            key=(a,b,word['word'])
            if key in groups:
                item=groups[key]
                item['time_begin']=min(float(item['time_begin']),begin)
                item['time_end']=max(float(item['time_end']),end)
            else:
                item=dict(word);groups[key]=item;result.append(item)
    return result


def expressive_bounds(parts, spoken, subtitles, frames, fps=25):
    """Align display parts to actual word onsets, independently of input offsets."""
    display = ''.join(parts)
    validate_text(display, spoken)
    words = native_source_words(subtitles)
    if not words: raise ValueError('Native word timestamps missing')
    native = ''; word_spans = []
    for word in words:
        text = word['word']; start = len(native); native += text
        begin, end = float(word['time_begin']), float(word['time_end'])
        if not math.isfinite(begin+end) or begin < 0 or end < begin:
            raise ValueError('Invalid native word timestamp')
        word_spans.append((start, len(native), begin, end))
    expected, display_spans = canonical(display)
    observed, native_spans = canonical(native)
    require_match(expected, observed, 'display/native timestamps')
    if not native_spans: raise ValueError('Native timestamps do not cover speech')
    times = []
    for a,b in native_spans:
        matches = [w for w in word_spans if w[0] < b and w[1] > a and any(ch.isalnum() for ch in native[w[0]:w[1]])]
        if not matches: raise ValueError('Native timestamps do not cover lexical span')
        times.append(min(w[2] for w in matches))
    if any(a > b for a,b in zip(times,times[1:])):
        raise ValueError('Non-monotonic native word timestamps')
    bounds = [0]; offset = 0
    for part in parts[:-1]:
        offset += len(part)
        candidates = [i for i,(a,b) in enumerate(display_spans) if a >= offset]
        if not candidates: raise ValueError('Caption boundary has no following native lexical word')
        frame = round(times[candidates[0]] * fps / 1000)
        if not bounds[-1] < frame < frames:
            raise ValueError('Non-monotonic expressive subtitle boundaries')
        bounds.append(frame)
    return bounds + [frames]


def voice_settings(raw):
    """Validated row overrides; fluent is automatic, whisper uses auditioned calm."""
    if not isinstance(raw, dict) or set(raw) - {'emotion','speed','pitch','vol'}:
        raise ValueError('voice_setting supports only emotion/speed/pitch/vol')
    result = dict(raw)
    emotion = result.pop('emotion', None)
    if emotion == 'whisper': emotion = 'calm'
    if emotion not in (None, 'auto', 'fluent'):
        if emotion not in {'happy','sad','angry','fearful','disgusted','surprised','calm'}:
            raise ValueError('Unsupported MiniMax emotion: '+str(emotion))
        result['emotion'] = emotion
    for key, lo, hi in [('speed',.5,2), ('pitch',-12,12), ('vol',0,10)]:
        if key in result:
            value = result[key]
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError(f'Invalid voice_setting.{key}: {value}')
            if key == 'pitch' and int(value) != value: raise ValueError('MiniMax pitch must be an integer')
    return result


def direction_settings(raw):
    if not isinstance(raw,dict) or set(raw)-{'title','badge','stamp','countdown_hours','proposal'}:
        raise ValueError('Unknown table direction field')
    for key, limit in [('title',24),('badge',12),('stamp',10)]:
        if key in raw and (not isinstance(raw[key],str) or len(raw[key]) > limit):
            raise ValueError(f'direction.{key} must be text <= {limit} characters')
    if 'countdown_hours' in raw:
        value = raw['countdown_hours']
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value < 0:
            raise ValueError('Invalid direction.countdown_hours')
    proposal = raw.get('proposal',{})
    if not isinstance(proposal,dict) or set(proposal)-{'id','service','exchange','window','status'}:
        raise ValueError('Unknown proposal card field')
    for key,value in proposal.items():
        if not isinstance(value,str) or len(value)>32:
            raise ValueError(f'direction.proposal.{key} must be text <= 32 characters')
    return raw
