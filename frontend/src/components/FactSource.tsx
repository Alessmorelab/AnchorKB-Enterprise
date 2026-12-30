import { shortTitle } from '@/chart/soundings'
import type { FactRead } from '@/client/types.gen'
import { EvidenceButton } from '@/components/Evidence'

/** 一条说法的出处，点开看原文并划出对应的那一句。 */
export function FactSource({ f }: { f: FactRead }) {
  return (
    <EvidenceButton
      documentId={f.document_id}
      chunkId={f.chunk_id}
      claim={f.summary || f.target}
      label={`${shortTitle(f.name, 40)}${f.page ? ` 第 ${f.page} 页` : ''}`}
      className="kb-source"
    />
  )
}
