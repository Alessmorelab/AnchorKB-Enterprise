import { useState } from 'react'
import type { CitationRead } from '@/client/types.gen'
import { EvidenceDrawer } from './Evidence'
import { SourceList } from './SourceList'

/** 引用列表，点击后弹窗显示原文。 */
export function CitationList({ citations }: { citations: CitationRead[] }) {
  const [focus, setFocus] = useState<CitationRead | null>(null)
  return (
    <>
      <SourceList citations={citations} onSelect={setFocus} />
      {focus?.document_id && focus.chunk_id && (
        <EvidenceDrawer
          documentId={focus.document_id}
          chunkId={focus.chunk_id}
          close={() => setFocus(null)}
        />
      )}
    </>
  )
}
