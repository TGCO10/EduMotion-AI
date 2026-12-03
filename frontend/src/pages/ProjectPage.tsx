import { Fragment, useEffect, useState, useCallback, useRef } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import api, { getErrorMessage } from '../lib/api'
import { Project, Transcript, Storyboard, RenderJob, Scene, AvatarConfig, CharacterImage, SourceRef } from '../types'
import StatusChip from '../components/StatusChip'
import AvatarEditor, { DEFAULT_AVATAR } from '../components/AvatarEditor'
import CharacterManager from '../components/CharacterManager'
import KnowledgeManager from '../components/KnowledgeManager'
import FlowImport from '../components/FlowImport'

function formatDuration(secs?: number | null) {
  if (!secs) return '—'
  const m = Math.floor(secs / 60)
  const s = Math.floor(secs % 60)
  return `${m}m ${s}s`
}

function formatDate(iso?: string | null) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('en-IN')
}

const PROCESSING_STAGES = [
  'validating_audio', 'transcribing', 'building_knowledge', 'generating_storyboard',
  'lipsync', 'animating_presenter', 'animating_board', 'rendering', 'validating_output',
]

function ProcessingBar({ stage }: { stage?: string | null }) {
  const idx = PROCESSING_STAGES.indexOf(stage ?? '')
  const pct = idx < 0 ? 5 : Math.round(((idx + 1) / PROCESSING_STAGES.length) * 100)
  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px' }}>
        <span style={{ fontFamily: '"Work Sans"', fontSize: '14px', textTransform: 'capitalize' }}>
          {stage ? stage.replace(/_/g, ' ') : 'queued'}
        </span>
        <span style={{ fontFamily: '"Space Mono"', fontSize: '14px' }}>{pct}%</span>
      </div>
      <div style={{ width: '100%', height: '8px', background: '#f0f0f0', border: '2px solid #000' }}>
        <div style={{ width: `${pct}%`, height: '100%', background: '#000', transition: 'width 0.5s' }} />
      </div>
    </div>
  )
}

function elementSummary(element: Scene['visual_elements'][number]) {
  if (element.content) return element.content
  const data = element.data ?? {}
  if (element.type === 'metric') return [data.value, data.label].filter(Boolean).join(' · ')
  if (element.type === 'flowchart' && Array.isArray(data.steps)) return data.steps.join(' → ')
  if (element.type === 'timeline' && Array.isArray(data.events)) {
    return data.events.map((event: any) => event?.label).filter(Boolean).join(' → ')
  }
  if (element.type === 'chart' && Array.isArray(data.labels)) return data.labels.join(', ')
  return ''
}

function SceneCard({
  scene,
  index,
  sourceMap,
}: {
  scene: Scene
  index: number
  sourceMap: Record<string, SourceRef>
}) {
  const [open, setOpen] = useState(false)
  return (
    <div style={{ border: '3px solid #000', marginBottom: '8px' }}>
      <div
        onClick={() => setOpen(!open)}
        style={{ padding: '14px 20px', cursor: 'pointer', display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: open ? '#000' : '#fff', color: open ? '#fff' : '#000' }}
      >
        <span style={{ fontFamily: '"Work Sans"', fontSize: '14px', fontWeight: 600 }}>
          BEAT {index + 1} &nbsp;·&nbsp; {scene.start_time.toFixed(1)}s — {scene.end_time.toFixed(1)}s
          {scene.title ? ` · ${scene.title}` : ''}
        </span>
        <span style={{ fontFamily: '"Space Mono"', fontSize: '12px' }}>
          {scene.presenter.camera || 'medium'} / {scene.presenter.gesture} {open ? '▲' : '▼'}
        </span>
      </div>
      {open && (
        <div style={{ padding: '20px', borderTop: '3px solid #000' }}>
          <div style={{ marginBottom: '12px' }}>
            <div className="label" style={{ marginBottom: '4px' }}>Transcript Reference</div>
            <div style={{ fontFamily: '"Work Sans"', fontSize: '15px', fontStyle: 'italic', borderLeft: '4px solid #000', paddingLeft: '12px', lineHeight: '1.6' }}>
              "{scene.transcript_ref}"
            </div>
          </div>
          <div style={{ marginBottom: '12px' }}>
            <div className="label" style={{ marginBottom: '4px' }}>On-Screen Explanation</div>
            <div style={{ fontFamily: '"Work Sans"', fontSize: '14px' }}>{scene.explanation || scene.educational_emphasis || '—'}</div>
          </div>
          {scene.motion_intent && (
            <div style={{ marginBottom: '12px' }}>
              <div className="label" style={{ marginBottom: '4px' }}>Continuous Motion</div>
              <div style={{ fontFamily: '"Work Sans"', fontSize: '14px' }}>{scene.motion_intent}</div>
            </div>
          )}
          {scene.visual_prompt && (
            <div style={{ marginBottom: '12px' }}>
              <div className="label" style={{ marginBottom: '4px' }}>LTX Visual Prompt (no text)</div>
              <div style={{ fontFamily: '"Work Sans"', fontSize: '14px', fontStyle: 'italic', borderLeft: '4px solid #000', paddingLeft: '12px', lineHeight: '1.6' }}>
                {scene.visual_prompt}
              </div>
            </div>
          )}
          {scene.slide_overlay_text && (
            <div style={{ marginBottom: '12px' }}>
              <div className="label" style={{ marginBottom: '4px' }}>Slide Overlay Text</div>
              <div style={{ fontFamily: '"Space Mono"', fontSize: '13px', whiteSpace: 'pre-wrap', background: '#f7f7f2', border: '2px solid #000', padding: '10px 12px', lineHeight: '1.6' }}>
                {scene.slide_overlay_text}
              </div>
            </div>
          )}
          {scene.visual_elements.length > 0 && (
            <div style={{ marginBottom: scene.sources?.length ? '12px' : 0 }}>
              <div className="label" style={{ marginBottom: '8px' }}>Visual Elements</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                {scene.visual_elements.map((el, i) => {
                  const citation = el.source ? sourceMap[el.source] : undefined
                  return (
                    <div key={i} style={{ padding: '6px 12px', border: '2px solid #000', fontFamily: '"Space Mono"', fontSize: '12px', maxWidth: '100%' }}>
                      <span style={{ fontWeight: 700 }}>[{el.type} @ {Math.round((el.reveal_at ?? 0) * 100)}%]</span>{' '}
                      {elementSummary(el).substring(0, 70)}
                      {el.detail ? ` — ${el.detail.substring(0, 40)}` : ''}
                      {el.source && (
                        <a
                          href={citation?.url || undefined}
                          target={citation?.url ? '_blank' : undefined}
                          rel="noreferrer"
                          style={{ marginLeft: '6px', fontFamily: '"Space Mono"', fontSize: '10px' }}
                          title={citation?.title || 'Source'}
                        >
                          [{el.source}]
                        </a>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          )}
          {scene.sources && scene.sources.length > 0 && (
            <div>
              <div className="label" style={{ marginBottom: '6px' }}>Citations</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                {scene.sources.map((label) => {
                  const source = sourceMap[label]
                  return (
                    <a
                      key={label}
                      href={source?.url || undefined}
                      target={source?.url ? '_blank' : undefined}
                      rel="noreferrer"
                      style={{ border: '2px solid #000', padding: '3px 8px', fontFamily: '"Space Mono"', fontSize: '10px', color: '#000', textDecoration: 'none' }}
                      title={source?.title || label}
                    >
                      {label} · {source?.title || 'Source'}{source?.locator ? ` · ${source.locator}` : ''}
                    </a>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [project, setProject] = useState<Project | null>(null)
  const [transcript, setTranscript] = useState<Transcript | null>(null)
  const [storyboard, setStoryboard] = useState<Storyboard | null>(null)
  const [renderJob, setRenderJob] = useState<RenderJob | null>(null)
  const [loading, setLoading] = useState(true)
  const [processing, setProcessing] = useState(false)
  const [error, setError] = useState('')
  const [videoUrl, setVideoUrl] = useState<string | null>(null)
  const [avatar, setAvatar] = useState<AvatarConfig>(DEFAULT_AVATAR)
  const [characters, setCharacters] = useState<CharacterImage[]>([])
  const avatarDirty = useRef(false)

  const fetchAll = useCallback(async () => {
    if (!id) return
    try {
      const [proj] = await Promise.all([api.get(`/projects/${id}`)])
      setProject(proj.data)
      if (!avatarDirty.current) {
        setAvatar({ ...DEFAULT_AVATAR, ...(proj.data.avatar_config ?? {}) })
      }

      await Promise.allSettled([
        api.get(`/projects/${id}/transcript`).then((r) => setTranscript(r.data)),
        api.get(`/projects/${id}/storyboard`).then((r) => setStoryboard(r.data)),
        api.get(`/projects/${id}/status`).then((r) => setRenderJob(r.data)),
        api.get(`/files/projects/${id}/characters`).then((r) => setCharacters(r.data)),
      ])
    } catch {
      setError('Failed to load project.')
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => {
    fetchAll()
  }, [fetchAll])

  // Poll while processing
  useEffect(() => {
    const inProgress = ['validating', 'transcribing', 'analysing', 'storyboarding', 'animating', 'rendering']
    if (project && inProgress.includes(project.status)) {
      const timer = setInterval(fetchAll, 5000)
      return () => clearInterval(timer)
    }
  }, [project?.status, fetchAll])

  // Fetch authenticated video blob for preview when completed
  useEffect(() => {
    let activeUrl: string | null = null
    let cancelled = false
    if (id && project?.status === 'completed' && project.output_filename) {
      api.get(`/files/projects/${id}/output`, { responseType: 'blob' })
        .then((res) => {
          if (cancelled) return
          const blob = new Blob([res.data], { type: 'video/mp4' })
          activeUrl = URL.createObjectURL(blob)
          setVideoUrl(activeUrl)
        })
        .catch(() => {
          if (!cancelled) setVideoUrl(null)
        })
    }
    return () => {
      cancelled = true
      if (activeUrl) URL.revokeObjectURL(activeUrl)
    }
  }, [id, project?.status, project?.output_filename])

  async function startProcessing() {
    if (!id) return
    setProcessing(true)
    setError('')
    try {
      const { data } = await api.post(`/projects/${id}/process`)
      setRenderJob(data)
      await fetchAll()
    } catch (err: any) {
      setError(getErrorMessage(err, 'Failed to start processing.'))
    } finally {
      setProcessing(false)
    }
  }

  async function regenerateStoryboard() {
    if (!id) return
    try {
      await api.post(`/projects/${id}/storyboard/regenerate`)
      alert('Storyboard regeneration queued.')
    } catch (err: any) {
      setError(getErrorMessage(err, 'Failed to regenerate storyboard.'))
    }
  }

  async function saveAvatar(rerender: boolean) {
    if (!id) return
    setError('')
    try {
      await api.patch(`/projects/${id}`, { avatar_config: avatar })
      avatarDirty.current = false
      if (rerender) {
        const { data } = await api.post(`/projects/${id}/rerender`)
        setRenderJob(data)
      }
      await fetchAll()
    } catch (err: any) {
      setError(getErrorMessage(err, rerender ? 'Failed to save and re-render.' : 'Failed to save avatar settings.'))
    }
  }

  function updateAvatar(value: AvatarConfig) {
    avatarDirty.current = true
    setAvatar(value)
  }

  function selectCharacter(characterId: string) {
    avatarDirty.current = true
    setAvatar((current) => ({
      ...DEFAULT_AVATAR,
      ...current,
      presenter_mode: 'image',
      character_asset_id: characterId,
    }))
  }

  async function deleteProject() {
    if (!id) return
    if (!window.confirm('Are you sure you want to permanently delete this project and all its data?')) return
    try {
      await api.delete(`/projects/${id}`)
      navigate('/')
    } catch (err: any) {
      setError(getErrorMessage(err, 'Failed to delete project.'))
    }
  }

  async function downloadOutput() {
    if (!id) return
    try {
      const response = await api.get(`/files/projects/${id}/output`, { responseType: 'blob' })
      const blob = new Blob([response.data], { type: 'video/mp4' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${project?.title ?? 'lecture'}.mp4`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    } catch {
      setError('Failed to download video.')
    }
  }

  if (loading) {
    return (
      <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div style={{ fontFamily: '"Work Sans"', fontSize: '18px' }}>LOADING...</div>
      </div>
    )
  }

  if (!project) {
    return (
      <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div style={{ fontFamily: '"Work Sans"', fontSize: '18px', color: '#FF0000' }}>Project not found.</div>
      </div>
    )
  }

  const isProcessing = ['validating', 'transcribing', 'analysing', 'storyboarding', 'animating', 'rendering'].includes(project.status)
  const canProcess = project.audio_filename && !isProcessing && project.status !== 'completed'
  const isCompleted = project.status === 'completed'
  const sourceMap: Record<string, SourceRef> = Object.fromEntries(
    (storyboard?.research_sources ?? []).map((source) => [source.label, source]),
  )

  return (
    <div style={{ minHeight: '100vh', background: '#fff' }}>
      {/* Nav */}
      <nav style={{ borderBottom: '5px solid #000', padding: '20px 40px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontFamily: '"Archivo Black"', fontSize: '24px' }}>EDUMOTION AI</span>
        <button className="btn-secondary" style={{ padding: '6px 16px', fontSize: '12px' }} onClick={() => navigate('/')}>
          ← DASHBOARD
        </button>
      </nav>

      <div style={{ maxWidth: '1100px', margin: '0 auto', padding: '48px 40px' }}>
        {/* Title + status */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '40px' }}>
          <div>
            <h2 style={{ fontFamily: '"Archivo Black"', fontSize: '40px', lineHeight: '1.1', marginBottom: '12px' }}>
              {project.title}
            </h2>
            <StatusChip status={project.status} />
            {project.description && (
              <p style={{ fontFamily: '"Work Sans"', fontSize: '15px', color: '#555', marginTop: '12px', lineHeight: '1.6' }}>
                {project.description}
              </p>
            )}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', alignItems: 'flex-end' }}>
            {canProcess && (
              <button className="btn-primary" style={{ fontSize: '15px', padding: '12px 28px' }} onClick={startProcessing} disabled={processing}>
                {processing ? 'STARTING...' : '▶ START PROCESSING'}
              </button>
            )}
            {isCompleted && (
              <button className="btn-primary" style={{ fontSize: '15px', padding: '12px 28px', background: '#008000', borderColor: '#008000' }} onClick={downloadOutput}>
                ⬇ DOWNLOAD MP4
              </button>
            )}
            {project.status === 'completed' && storyboard && (
              <button className="btn-secondary" style={{ fontSize: '12px', padding: '8px 16px' }} onClick={regenerateStoryboard}>
                REGENERATE TIMELINE
              </button>
            )}
            <button className="btn-destructive" style={{ fontSize: '12px', padding: '8px 16px' }} onClick={deleteProject}>
              DELETE PROJECT
            </button>
          </div>
        </div>

        {error && (
          <div style={{ padding: '12px', border: '3px solid #FF0000', color: '#FF0000', marginBottom: '24px', fontFamily: '"Space Mono"', fontSize: '13px' }}>
            {error}
          </div>
        )}

        {project.error_message && (
          <div style={{ padding: '16px', border: '3px solid #FF0000', color: '#FF0000', marginBottom: '24px', fontFamily: '"Work Sans"', fontSize: '14px', background: '#fff5f5' }}>
            <strong>Processing Error:</strong> {project.error_message}
          </div>
        )}

        {/* Two-column layout */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '24px', marginBottom: '24px' }}>
          {/* Audio info */}
          <div className="card">
            <h4 style={{ marginBottom: '16px', textTransform: 'uppercase', letterSpacing: '1px' }}>Audio Source</h4>
            {project.audio_filename ? (
              <dl style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '8px 20px' }}>
                {[
                  ['File', project.audio_filename],
                  ['Duration', formatDuration(project.audio_duration_seconds)],
                  ['Codec', project.audio_codec || '—'],
                  ['Uploaded', formatDate(project.created_at)],
                ].map(([k, v]) => (
                  <Fragment key={k}>
                    <dt style={{ fontFamily: '"Work Sans"', fontSize: '12px', textTransform: 'uppercase', letterSpacing: '1px', color: '#555', paddingTop: '4px' }}>{k}</dt>
                    <dd style={{ fontFamily: '"Space Mono"', fontSize: '14px', overflowWrap: 'anywhere' }}>{v}</dd>
                  </Fragment>
                ))}
              </dl>
            ) : (
              <p style={{ fontFamily: '"Work Sans"', fontSize: '14px', color: '#555' }}>No audio uploaded.</p>
            )}
          </div>

          {/* Processing status */}
          <div className="card">
            <h4 style={{ marginBottom: '16px', textTransform: 'uppercase', letterSpacing: '1px' }}>Processing</h4>
            {renderJob ? (
              <div>
                {isProcessing && <ProcessingBar stage={renderJob.stage} />}
                <dl style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '8px 20px', marginTop: '16px' }}>
                  {[
                    ['Status', renderJob.status.toUpperCase()],
                    ['Stage', renderJob.stage || '—'],
                    ['Attempt', String(renderJob.attempt)],
                    ['Started', formatDate(renderJob.started_at)],
                    ['Completed', formatDate(renderJob.completed_at)],
                  ].map(([k, v]) => (
                    <Fragment key={k}>
                      <dt style={{ fontFamily: '"Work Sans"', fontSize: '12px', textTransform: 'uppercase', letterSpacing: '1px', color: '#555', paddingTop: '4px' }}>{k}</dt>
                      <dd style={{ fontFamily: '"Space Mono"', fontSize: '14px' }}>{v}</dd>
                    </Fragment>
                  ))}
                </dl>
                {renderJob.error_message && (
                  <div style={{ marginTop: '12px', padding: '10px', border: '2px solid #FF0000', color: '#FF0000', fontFamily: '"Space Mono"', fontSize: '12px' }}>
                    {renderJob.error_message}
                  </div>
                )}
              </div>
            ) : (
              <p style={{ fontFamily: '"Work Sans"', fontSize: '14px', color: '#555' }}>
                {project.audio_filename ? 'Click "Start Processing" to begin.' : 'Upload audio first.'}
              </p>
            )}
          </div>
        </div>

        {/* Knowledge base */}
        <div className="card" style={{ marginBottom: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '20px', marginBottom: '16px' }}>
            <div>
              <h4 style={{ textTransform: 'uppercase', letterSpacing: '1px', marginBottom: '6px' }}>Knowledge Base</h4>
              <p style={{ fontFamily: '"Work Sans"', fontSize: '13px', color: '#555' }}>
                Ground the lecture in your documents and current web research. Facts are retrieved with
                citations like <strong>K1</strong> and <strong>W1</strong>, then shown on the board.
              </p>
            </div>
          </div>
          <KnowledgeManager
            projectId={id ?? ''}
            title={project.title}
            config={project.knowledge_config}
            onChanged={fetchAll}
          />
        </div>

        {/* Character images */}
        <div className="card" style={{ marginBottom: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '20px', marginBottom: '16px' }}>
            <div>
              <h4 style={{ textTransform: 'uppercase', letterSpacing: '1px', marginBottom: '6px' }}>Characters</h4>
              <p style={{ fontFamily: '"Work Sans"', fontSize: '13px', color: '#555' }}>
                Use your own artwork instead of the built-in drawing. Tag each image with the pose it shows.
              </p>
            </div>
          </div>
          <CharacterManager
            projectId={id ?? ''}
            characters={characters}
            onChanged={fetchAll}
            onSelectPrimary={selectCharacter}
          />
        </div>

        {/* Flow import */}
        <div className="card" style={{ marginBottom: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '20px', marginBottom: '16px' }}>
            <div>
              <h4 style={{ textTransform: 'uppercase', letterSpacing: '1px', marginBottom: '6px' }}>Flow Studio &amp; B-Roll</h4>
              <p style={{ fontFamily: '"Work Sans"', fontSize: '13px', color: '#555' }}>
                Generate character poses and capped decorative shots in Google Flow, then import them here.
              </p>
            </div>
          </div>
          <FlowImport projectId={id ?? ''} onChanged={fetchAll} />
        </div>

        {/* Avatar customisation */}
        <div className="card" style={{ marginBottom: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '20px', marginBottom: '20px' }}>
            <div>
              <h4 style={{ textTransform: 'uppercase', letterSpacing: '1px', marginBottom: '6px' }}>Presenter &amp; Motion</h4>
              <p style={{ fontFamily: '"Work Sans"', fontSize: '13px', color: '#555' }}>
                One continuous cinematic shot: no scene resets. The presenter drifts, breathes, blinks and
                lip-syncs every frame. Re-rendering reuses your transcript and timeline, so it costs no
                extra Gemini request.
              </p>
            </div>
            <div style={{ display: 'flex', gap: '8px', flexShrink: 0 }}>
              <button className="btn-secondary" style={{ padding: '8px 14px', fontSize: '12px' }} onClick={() => saveAvatar(false)}>
                SAVE AVATAR
              </button>
              {(isCompleted || project.status === 'failed') && (
                <button className="btn-primary" style={{ padding: '8px 14px', fontSize: '12px' }} onClick={() => saveAvatar(true)}>
                  SAVE &amp; RE-RENDER
                </button>
              )}
            </div>
          </div>
          <AvatarEditor value={avatar} onChange={updateAvatar} />
        </div>

        {/* Output — Video Preview + Download */}
        {isCompleted && project.output_filename && (
          <div className="card-elevated" style={{ marginBottom: '24px', borderColor: '#008000' }}>
            <h4 style={{ marginBottom: '16px', textTransform: 'uppercase', letterSpacing: '1px', color: '#008000' }}>
              ✓ Output Video Ready
            </h4>

            {/* Video preview player */}
            <div style={{ marginBottom: '20px', border: '3px solid #000', background: '#000', lineHeight: 0 }}>
              {videoUrl ? (
                <video
                  controls
                  preload="metadata"
                  style={{ width: '100%', maxHeight: '480px', display: 'block' }}
                  src={videoUrl}
                >
                  Your browser does not support video playback.
                </video>
              ) : (
                <div style={{ padding: '40px', color: '#fff', textAlign: 'center', fontFamily: '"Space Mono"', fontSize: '13px' }}>
                  LOADING VIDEO PREVIEW...
                </div>
              )}
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <div style={{ fontFamily: '"Space Mono"', fontSize: '14px' }}>{project.output_filename}</div>
                <div style={{ fontFamily: '"Work Sans"', fontSize: '14px', color: '#555', marginTop: '4px' }}>
                  Duration: {formatDuration(project.output_duration_seconds)} · Completed: {formatDate(project.completed_at)}
                </div>
              </div>
              <button className="btn-primary" style={{ background: '#008000', borderColor: '#008000', fontSize: '15px', padding: '12px 28px' }} onClick={downloadOutput}>
                ⬇ DOWNLOAD MP4
              </button>
            </div>
          </div>
        )}

        {/* Transcript */}
        {transcript && (
          <div className="card" style={{ marginBottom: '24px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
              <h4 style={{ textTransform: 'uppercase', letterSpacing: '1px' }}>Transcript</h4>
              <span style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#555' }}>
                Provider: {transcript.provider || '—'} · Language: {transcript.language || '—'} · Segments: {transcript.segments?.length ?? 0}
              </span>
            </div>
            <div style={{
              maxHeight: '200px', overflowY: 'auto',
              padding: '16px', background: '#f8f8f8', border: '2px solid #000',
              fontFamily: '"Work Sans"', fontSize: '15px', lineHeight: '1.7', color: '#000',
            }}>
              {transcript.full_text || 'No transcript text available.'}
            </div>
          </div>
        )}

        {/* Storyboard */}
        {storyboard && storyboard.scenes && storyboard.scenes.length > 0 && (
          <div className="card" style={{ marginBottom: '24px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
              <h4 style={{ textTransform: 'uppercase', letterSpacing: '1px' }}>
                Timeline — {storyboard.main_topic}
              </h4>
              <span style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#555' }}>
                v{storyboard.version} · {storyboard.scenes.length} beats · {storyboard.research_sources?.length ?? 0} cited sources
              </span>
            </div>
            {storyboard.scenes.map((scene, i) => (
              <SceneCard key={scene.scene_id} scene={scene} index={i} sourceMap={sourceMap} />
            ))}
          </div>
        )}

        {/* Timeline metadata */}
        <div style={{ borderTop: '3px solid #000', paddingTop: '24px', display: 'flex', gap: '40px', flexWrap: 'wrap' }}>
          {[
            ['Created', formatDate(project.created_at)],
            ['Last Updated', formatDate(project.updated_at)],
            ['Project ID', project.id],
          ].map(([label, val]) => (
            <div key={label as string}>
              <div style={{ fontFamily: '"Work Sans"', fontSize: '11px', textTransform: 'uppercase', letterSpacing: '1px', color: '#888' }}>{label}</div>
              <div style={{ fontFamily: '"Space Mono"', fontSize: '13px', marginTop: '4px' }}>{val}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
