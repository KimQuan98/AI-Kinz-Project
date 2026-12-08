// M6 S4 review corrections: the Generate captions warning (pure helpers).
import { describe, expect, it } from 'vitest'
import { CLIP_MOVE_WARNING } from './transcribeHelpers'

describe('Generate captions warning', () => {
  it('is the approved text', () => {
    expect(CLIP_MOVE_WARNING).toBe('Generated captions are placed at their current timeline positions. If you move or trim the '
      + 'source clips afterwards, the captions will not automatically follow them. Arrange your clips before generating captions.')
  })
})
