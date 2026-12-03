export interface User {
  id: string
  email: string
  username: string
  full_name?: string
  is_active: boolean
  created_at: string
}

export type ArtStyle = 'ghibli' | 'pixel' | 'anime' | 'none'
export type CharacterPose =
  | 'default' | 'idle' | 'explaining' | 'pointing' | 'thinking'
  | 'writing' | 'happy' | 'excited' | 'concerned'

export interface AvatarConfig {
  style: 'teacher' | 'scientist' | 'mentor' | 'student'
  skin_tone: string
  hair_color: string
  shirt_color: string
  accent_color: string
  background_theme: 'classroom' | 'ocean' | 'sunset' | 'neutral'
  motion: 'calm' | 'normal' | 'energetic'
  presenter_mode?: 'auto' | 'image' | 'drawn'
  art_style?: ArtStyle
  character_asset_id?: string
  remove_background?: boolean
  mirror_character?: boolean
  mouth_x?: number
  mouth_y?: number
  mouth_width?: number
  mouth_height?: number
}

export interface KnowledgeConfig {
  web_research_enabled: boolean
  max_web_sources: number
}

export interface CharacterImage {
  id: string
  project_id: string
  filename: string
  label: string
  role: 'presenter' | 'supporting' | 'prop'
  pose: CharacterPose
  width?: number | null
  height?: number | null
  is_primary: boolean
  created_at: string
}

export interface Project {
  id: string
  title: string
  description?: string
  avatar_config?: AvatarConfig
  knowledge_config?: KnowledgeConfig
  status: string
  audio_filename?: string
  audio_duration_seconds?: number
  audio_codec?: string
  created_at: string
  updated_at: string
  completed_at?: string
  error_message?: string
  output_filename?: string
  output_duration_seconds?: number
}

export interface TranscriptSegment {
  start: number
  end: number
  text: string
  confidence?: number
}

export interface Transcript {
  id: string
  project_id: string
  full_text?: string
  language?: string
  segments?: TranscriptSegment[]
  provider?: string
  created_at: string
}

export interface VisualElement {
  type: string
  content: string
  position?: string
  detail?: string
  reveal_at?: number
  data?: Record<string, any>
  source?: string
}

export interface SourceRef {
  label: string
  title: string
  url: string
  kind: 'document' | 'web' | string
  locator: string
}

export interface ScenePresenter {
  expression: string
  gesture: string
  head_movement: string
  camera?: string
  energy?: string
}

export interface Scene {
  scene_id: string
  start_time: number
  end_time: number
  transcript_ref: string
  presenter: ScenePresenter
  visual_elements: VisualElement[]
  animation_instructions: string
  scene_transition: string
  educational_emphasis: string
  title?: string
  explanation?: string
  motion_intent?: string
  visual_prompt?: string
  slide_overlay_text?: string
  sources?: string[]
}

export interface Storyboard {
  id: string
  project_id: string
  version: number
  main_topic?: string
  scenes?: Scene[]
  research_sources?: SourceRef[]
  created_at: string
  updated_at: string
}

export interface RenderJob {
  id: string
  project_id: string
  celery_task_id?: string
  status: string
  stage?: string
  attempt: number
  error_message?: string
  started_at?: string
  completed_at?: string
  created_at: string
}

export interface KnowledgeDocument {
  id: string
  filename: string
  file_type: string
  file_size_bytes?: number | null
  has_text: boolean
  created_at: string
}

export interface KnowledgeSource {
  id: string
  source_type: 'document' | 'web' | string
  source_name: string
  source_url?: string | null
  locator?: string | null
  chunk_index: number
  preview: string
  created_at: string
}

export interface KnowledgeStatus {
  project_id: string
  document_count: number
  chunk_count: number
  web_source_count: number
  web_research_enabled: boolean
  max_web_sources: number
  documents: KnowledgeDocument[]
  sources: KnowledgeSource[]
}

export interface BrollClip {
  id: string
  project_id: string
  filename: string
  label: string
  purpose: 'intro' | 'transition' | 'concept' | string
  start_time: number
  duration: number
  width?: number | null
  height?: number | null
  created_at: string
}

export interface FlowCharacterPrompt {
  pose: CharacterPose | string
  title: string
  prompt: string
  negative_prompt: string
}

export interface FlowBrollShot {
  shot_id: string
  start_time: number
  duration: number
  title: string
  prompt: string
  reason: string
}

export interface FlowPrompts {
  project_id: string
  art_style: ArtStyle | string
  character_prompts: FlowCharacterPrompt[]
  broll_shots: FlowBrollShot[]
  instructions: string[]
}
