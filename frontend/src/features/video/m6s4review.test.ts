// M6 S4 review corrections: the language-check notice and the Generate
// captions warning (pure helpers).
import { describe, expect, it } from 'vitest'
import type { LanguageCheck } from '../../types/video'
import { CLIP_MOVE_WARNING, languageLabel, languageNotice } from './transcribeHelpers'

const check = (o: Partial<LanguageCheck>): LanguageCheck => ({
  requested: 'en', detected: 'zh', probability: 1, requested_probability: 0, method: 'check', min_probability: 0.8,
  status: 'mismatch', ...o,
})

describe('languageNotice', () => {
  it('mismatch: the owner-approved wording with the detected language and confidence', () => {
    const n = languageNotice(check({}))
    expect(n?.kind).toBe('mismatch')
    expect(n?.detected).toBe('zh')
    expect(n?.text).toBe('You selected English, but the speech appears to be Chinese (zh, 100%). '
      + 'Transcribing with the wrong language may produce incorrect text and unreliable word timings.')
  })
  it('uncertain: worded as a possibility, never as a definite warning', () => {
    const n = languageNotice(check({ status: 'uncertain', detected: 'id', requested: 'ms', probability: 0.71 }))
    expect(n?.kind).toBe('uncertain')
    expect(n?.text).toMatch(/^The speech may be Indonesian \(id, 71%\) rather than Malay/)
    expect(n?.text).not.toMatch(/appears to be/)
  })
  it('no notice for a match, automatic detection, no check, or an old transcript', () => {
    expect(languageNotice(check({ status: 'match', detected: 'en' }))).toBeNull()
    expect(languageNotice(check({ status: 'auto', requested: 'auto' }))).toBeNull()
    expect(languageNotice(check({ status: 'not_checked', detected: null }))).toBeNull()
    expect(languageNotice(undefined)).toBeNull()
  })
  it('languageLabel', () => {
    expect(languageLabel('zh')).toBe('Chinese')
    expect(languageLabel('ms')).toBe('Malay')
  })
})

describe('Generate captions warning', () => {
  it('is the approved text', () => {
    expect(CLIP_MOVE_WARNING).toBe('Generated captions are placed at their current timeline positions. If you move or trim the '
      + 'source clips afterwards, the captions will not automatically follow them. Arrange your clips before generating captions.')
  })
})
