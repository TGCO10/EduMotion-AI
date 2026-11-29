export interface User {
  id: string
  email: string
  username: string
  full_name?: string
  is_active: boolean
  created_at: string
}

export interface AvatarConfig {
  style: 'teacher' | 'scientist' | 'mentor' | 'student'
  skin_tone: string
  hair_color: string
  shirt_color: string
  accent_color: string
  background_theme: 'classroom' | 'ocean' | 'sunset' | 'neutral'
  motion: 'calm' | 'normal' | 'energetic'
  presenter_mode?: 'auto' | 'image' | 'drawn'
  character_asset_id?: string
  remove_background?: boolean
  mirror_character?: boolean
  mouth_x?: number
  mouth_y?: number
  mouth_width?: number
  mouth_height?: number
}

export interface CharacterImage {
  id: string
  project_id: string
  filename: string
  label: string
  role: 'presenter' | 'supporting' | 'prop'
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
}

export interface Storyboard {
  id: string
  project_id: string
  version: number
  main_topic?: string
  scenes?: Scene[]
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
