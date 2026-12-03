import { useCallback, useEffect, useState } from 'react'
import api, { getErrorMessage } from '../lib/api'
import { KnowledgeConfig, KnowledgeStatus } from '../types'

const DEFAULT_CONFIG: KnowledgeConfig = { web_research_enabled: true, max_web_sources: 6 }

export default function KnowledgeManager({
  projectId,
  title,
  config,
  onChanged,
}: {
  projectId: string
  title: string
  config?: KnowledgeConfig
  onChanged: () => Promise<void> | void
}) {
  const [status, setStatus] = useState<KnowledgeStatus | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [topic, setTopic] = useState(title)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [summary, setSummary] = useState('')
  const effectiveConfig = { ...DEFAULT_CONFIG, ...(config ?? {}) }

  const fetchStatus = useCallback(async () => {
    try {
      const { data } = await api.get(`/projects/${projectId}/knowledge`)
      setStatus(data)
    } catch (err) {
      setError(getErrorMessage(err, 'Could not load the knowledge base.'))
    }
  }, [projectId])

  useEffect(() => {
    fetchStatus()
  }, [fetchStatus])

  useEffect(() => {
    setTopic(title)
  }, [title])

  async function uploadDocument() {
    if (!file) return
    setBusy('upload')
    setError('')
    try {
      const form = new FormData()
      form.append('file', file)
      await api.post(`/files/projects/${projectId}/document`, form)
      setFile(null)
      await fetchStatus()
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not upload the document.'))
    } finally {
      setBusy('')
    }
  }

  async function deleteDocument(documentId: string, filename: string) {
    if (!window.confirm(`Remove ${filename} from the knowledge base?`)) return
    setBusy('delete')
    setError('')
    try {
      await api.delete(`/projects/${projectId}/documents/${documentId}`)
      await fetchStatus()
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not delete the document.'))
    } finally {
      setBusy('')
    }
  }

  async function reindex() {
    setBusy('reindex')
    setError('')
    try {
      const { data } = await api.post(`/projects/${projectId}/knowledge/reindex`)
      setStatus(data)
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not rebuild the index.'))
    } finally {
      setBusy('')
    }
  }

  async function research() {
    setBusy('research')
    setError('')
    setSummary('')
    try {
      const { data } = await api.post(`/projects/${projectId}/knowledge/research`, {
        topic: topic.trim() || title,
        max_sources: effectiveConfig.web_research_enabled ? effectiveConfig.max_web_sources : 1,
      })
      setSummary(data.summary || '')
      await fetchStatus()
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Web research failed. Check the Gemini key and try again.'))
    } finally {
      setBusy('')
    }
  }

  async function updateConfig(next: KnowledgeConfig) {
    setBusy('config')
    setError('')
    try {
      await api.patch(`/projects/${projectId}`, { knowledge_config: next })
      await fetchStatus()
      await onChanged()
    } catch (err) {
      setError(getErrorMessage(err, 'Could not save knowledge settings.'))
    } finally {
      setBusy('')
    }
  }

  const webSources = status?.sources.filter((source) => source.source_type === 'web') ?? []
  const documentSources = status?.sources.filter((source) => source.source_type !== 'web') ?? []

  return (
    <div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '12px', marginBottom: '18px' }}>
        {[
          ['Documents', status?.document_count ?? 0],
          ['Indexed chunks', status?.chunk_count ?? 0],
          ['Web sources', status?.web_source_count ?? 0],
        ].map(([label, value]) => (
          <div key={label} style={{ border: '2px solid #000', padding: '12px', background: '#f8f8f8' }}>
            <div style={{ fontFamily: '"Space Mono"', fontSize: '24px', fontWeight: 700 }}>{value}</div>
            <div style={{ fontFamily: '"Work Sans"', fontSize: '11px', textTransform: 'uppercase', letterSpacing: '1px', color: '#555' }}>{label}</div>
          </div>
        ))}
      </div>

      {error && (
        <div style={{ padding: '10px', border: '2px solid #FF0000', color: '#FF0000', fontFamily: '"Space Mono"', fontSize: '12px', marginBottom: '14px' }}>
          {error}
        </div>
      )}

      <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: '16px' }}>
        <div style={{ flex: 1, minWidth: '220px' }}>
          <label className="label">SUPPORTING DOCUMENT</label>
          <input
            className="input"
            type="file"
            accept=".pdf,.pptx,.docx,.txt,.md,.markdown"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </div>
        <button className="btn-primary" style={{ padding: '10px 18px', fontSize: '12px' }} onClick={uploadDocument} disabled={!!busy || !file}>
          {busy === 'upload' ? 'INDEXING...' : 'ADD DOCUMENT'}
        </button>
        <button className="btn-secondary" style={{ padding: '10px 18px', fontSize: '12px' }} onClick={reindex} disabled={!!busy}>
          {busy === 'reindex' ? 'REBUILDING...' : 'REBUILD INDEX'}
        </button>
      </div>

      {status && status.documents.length > 0 ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '18px' }}>
          {status.documents.map((document) => (
            <div key={document.id} style={{ display: 'flex', justifyContent: 'space-between', gap: '12px', alignItems: 'center', border: '2px solid #000', padding: '10px 12px' }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontFamily: '"Space Mono"', fontSize: '13px', overflowWrap: 'anywhere' }}>{document.filename}</div>
                <div style={{ fontFamily: '"Work Sans"', fontSize: '11px', color: '#555' }}>
                  {document.file_type.toUpperCase()} · {document.has_text ? 'text extracted' : 'no text found'} ·{' '}
                  {document.file_size_bytes ? `${Math.max(1, Math.round(document.file_size_bytes / 1024))} KB` : 'size unknown'}
                </div>
              </div>
              <button
                className="btn-destructive"
                style={{ padding: '5px 9px', fontSize: '10px', flexShrink: 0 }}
                onClick={() => deleteDocument(document.id, document.filename)}
                disabled={!!busy}
              >
                REMOVE
              </button>
            </div>
          ))}
        </div>
      ) : (
        <div style={{ padding: '14px', border: '2px dashed #999', fontFamily: '"Work Sans"', fontSize: '13px', color: '#666', marginBottom: '18px' }}>
          Add PDF, PPTX, DOCX, TXT or Markdown notes to ground the lesson in your own material.
        </div>
      )}

      <div style={{ borderTop: '2px solid #ddd', paddingTop: '16px' }}>
        <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: '12px' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontFamily: '"Work Sans"', fontSize: '13px', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={effectiveConfig.web_research_enabled}
              onChange={(e) => updateConfig({ ...effectiveConfig, web_research_enabled: e.target.checked })}
              disabled={!!busy}
              style={{ width: '17px', height: '17px' }}
            />
            Web research with Google Search
          </label>
          <div style={{ width: '130px' }}>
            <label className="label" style={{ fontSize: '11px' }}>MAX WEB SOURCES</label>
            <select
              className="input"
              value={effectiveConfig.max_web_sources}
              onChange={(e) => updateConfig({ ...effectiveConfig, max_web_sources: Number(e.target.value) })}
              disabled={!!busy || !effectiveConfig.web_research_enabled}
              style={{ padding: '6px 8px', fontSize: '12px' }}
            >
              {[0, 2, 4, 6, 8, 10, 12].map((count) => (
                <option key={count} value={count}>{count}</option>
              ))}
            </select>
          </div>
        </div>

        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div style={{ flex: 1, minWidth: '220px' }}>
            <label className="label">RESEARCH TOPIC</label>
            <input className="input" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="Topic or question to verify" />
          </div>
          <button className="btn-secondary" style={{ padding: '10px 18px', fontSize: '12px' }} onClick={research} disabled={!!busy || !effectiveConfig.web_research_enabled}>
            {busy === 'research' ? 'RESEARCHING...' : 'RESEARCH NOW'}
          </button>
        </div>

        {summary && (
          <div style={{ marginTop: '12px', padding: '12px', background: '#f8f8f8', border: '2px solid #000', fontFamily: '"Work Sans"', fontSize: '13px', lineHeight: '1.6' }}>
            <strong>Research summary:</strong> {summary}
          </div>
        )}
      </div>

      {(documentSources.length > 0 || webSources.length > 0) && (
        <details style={{ marginTop: '18px' }}>
          <summary style={{ cursor: 'pointer', fontFamily: '"Space Mono"', fontSize: '12px', fontWeight: 700 }}>
            INDEXED SOURCES ({status?.sources.length ?? 0})
          </summary>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '10px', maxHeight: '320px', overflowY: 'auto' }}>
            {[...documentSources, ...webSources].map((source) => (
              <div key={source.id} style={{ borderLeft: `5px solid ${source.source_type === 'web' ? '#FF6B35' : '#000'}`, padding: '6px 10px', background: '#fafafa' }}>
                <div style={{ fontFamily: '"Space Mono"', fontSize: '11px', fontWeight: 700 }}>
                  [{source.source_type === 'web' ? 'W' : 'K'}] {source.source_name}
                  {source.locator ? ` · ${source.locator}` : ''}
                </div>
                <div style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#555', lineHeight: '1.5', marginTop: '3px' }}>
                  {source.preview}
                </div>
                {source.source_url && (
                  <a href={source.source_url} target="_blank" rel="noreferrer" style={{ fontFamily: '"Space Mono"', fontSize: '10px' }}>
                    {source.source_url}
                  </a>
                )}
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  )
}
