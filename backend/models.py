from typing import List, Optional, Dict, Any, Union
from pydantic import BaseModel, Field


class WorkExperience(BaseModel):
    title: Optional[str] = None
    company: Optional[str] = None
    duration: Optional[str] = None
    years: Optional[float] = 0.0
    description: Optional[str] = None


class Education(BaseModel):
    degree: Optional[str] = None
    institution: Optional[str] = None
    year: Optional[str] = None


class CategorizedSkills(BaseModel):
    programming_languages: List[str] = []
    frameworks_libraries: List[str] = []
    cloud_devops: List[str] = []
    databases_data: List[str] = []
    ai_ml_analytics: List[str] = []
    tools_platforms: List[str] = []
    business_operations: List[str] = []
    soft_skills: List[str] = []
    all_skills: List[str] = []


class ParsedResume(BaseModel):
    full_name: Optional[str] = "Applicant"
    email: Optional[str] = None
    phone: Optional[str] = None
    links: List[str] = []
    summary: Optional[str] = None
    total_years_experience: float = 0.0
    seniority_level: str = "Entry-Level"
    skills: CategorizedSkills = Field(default_factory=CategorizedSkills)
    experience: List[WorkExperience] = []
    education: List[Education] = []
    certifications: List[str] = []
    raw_text_preview: str = ""


class ONetSkillItem(BaseModel):
    name: str
    description: Optional[str] = None
    category: Optional[str] = "Skill"
    matched: bool = False


class SkillGapItem(BaseModel):
    skill: str
    category: str
    importance: str  # "Critical", "Recommended", "Bonus"
    learning_resource_hint: Optional[str] = None


class ScoreBreakdown(BaseModel):
    skill_score: float = 0.0          # 0 - 100 scale (Weight: 45%)
    experience_score: float = 0.0     # 0 - 100 scale (Weight: 25%)
    impact_score: float = 0.0         # 0 - 100 scale (Weight: 15%)
    hygiene_score: float = 0.0        # 0 - 100 scale (Weight: 15%)
    weighted_skill: float = 0.0       # 0.45 * skill_score
    weighted_experience: float = 0.0  # 0.25 * experience_score
    weighted_impact: float = 0.0      # 0.15 * impact_score
    weighted_hygiene: float = 0.0     # 0.15 * hygiene_score


class JobProfileMatch(BaseModel):
    soc_code: str
    title: str
    description: str
    match_score: int  # 0 - 100
    confidence: str  # "High", "Moderate", "Emerging"
    bright_outlook: bool = False
    bright_outlook_category: Optional[str] = None
    median_annual_salary: Optional[str] = None
    job_zone: Optional[int] = None
    job_zone_title: Optional[str] = None
    sample_titles: List[str] = []
    matched_skills: List[str] = []
    missing_skills: List[SkillGapItem] = []
    core_tasks: List[str] = []
    tools_and_technology: List[str] = []
    why_suited: str
    upskilling_path: List[str] = []
    ats_keywords_to_add: List[str] = []
    score_breakdown: Optional[ScoreBreakdown] = None


class AnalysisResult(BaseModel):
    candidate_summary: str
    profile: ParsedResume
    primary_domain: str
    estimated_seniority: str
    suitable_job_profiles: List[JobProfileMatch]
    general_strengths: List[str]
    critical_skill_gaps: List[str]
    career_pathways: List[Dict[str, Any]]
    resume_optimization_tips: List[str]
    data_source: str  # "O*NET Live API" or "O*NET Comprehensive Taxonomy"
    ai_model_used: str


class ChatMessage(BaseModel):
    role: str = Field(..., max_length=20)  # "user" or "assistant"
    content: str = Field(..., min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    chat_history: List[ChatMessage] = Field(default=[], max_length=20)
    analysis_context: Optional[Dict[str, Any]] = None


class ChatResponse(BaseModel):
    reply: str
    suggested_questions: List[str] = []


class SettingsModel(BaseModel):
    onet_api_key: Optional[str] = Field(default="", max_length=256)
    onet_username: Optional[str] = Field(default="", max_length=256)
    onet_password: Optional[str] = Field(default="", max_length=256)
    onet_version: str = Field(default="v2", max_length=16)  # "v2" or "v1.9"
    gemini_api_key: Optional[str] = Field(default="", max_length=256)
    supabase_url: Optional[str] = Field(default="", max_length=512)
    supabase_key: Optional[str] = Field(default="", max_length=512)


class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    full_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)


class UserLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: Union[int, str]
    email: str
    full_name: str
    mfa_enabled: Optional[bool] = False
    created_at: Optional[str] = None


class UpdateProfileRequest(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=120)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class DeleteAccountRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)
    confirmation: str = Field(..., min_length=1, max_length=32)


class AuthResponse(BaseModel):
    user: Optional[UserResponse] = None
    token: Optional[str] = ""
    message: str = "Success"
    mfa_required: Optional[bool] = False
    temp_token: Optional[str] = None


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)


class ResetPasswordRequest(BaseModel):
    email: Optional[str] = Field(default=None, max_length=254)
    code: Optional[str] = Field(default=None, max_length=32)
    recovery_token: Optional[str] = Field(default=None, max_length=8000)
    new_password: str = Field(..., min_length=6, max_length=128)


class MfaVerifyLoginRequest(BaseModel):
    temp_token: str = Field(..., min_length=10, max_length=8000)
    code: str = Field(..., min_length=6, max_length=12)


class MfaEnableRequest(BaseModel):
    secret: str = Field(..., min_length=16, max_length=128)
    code: str = Field(..., min_length=6, max_length=12)


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_url: str
    qr_preview_url: str
    manual_entry_key: str


class SummaryAgentRequest(BaseModel):
    user_instruction: Optional[str] = Field(default="", max_length=1000)
    current_summary: Optional[str] = Field(default="", max_length=4000)
    target_title: Optional[str] = Field(default="", max_length=200)
    skills: Optional[Dict[str, str]] = None
    experience_highlights: Optional[List[str]] = Field(default=None, max_length=20)
    custom_gemini_key: Optional[str] = Field(default=None, max_length=256)


class SummaryAgentResponse(BaseModel):
    summary: str
    suggested_refinements: List[str] = []


