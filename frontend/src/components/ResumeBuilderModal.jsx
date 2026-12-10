import React, { useState, useEffect, useRef } from 'react';
import {
  X,
  FileText,
  Sparkles,
  Download,
  Copy,
  Check,
  Plus,
  Trash2,
  Printer,
  ChevronDown,
  ChevronUp,
  Search,
  User,
  Briefcase,
  GraduationCap,
  Code2,
  FolderGit2,
  AlignLeft,
  ArrowRight,
  RotateCcw,
  Compass,
  Loader2,
  Edit3,
  LogIn
} from 'lucide-react';
import { RESUME_TEMPLATES, formatResumeAsText } from '../utils/resumeTemplates';
import { safeFetchJson } from '../utils/apiClient';
import { COUNTRY_CALLING_CODES } from '../utils/countryCodes';
import {
  PROGRAMMING_LANGUAGES_DATA,
  FRAMEWORKS_LIBRARIES_DATA,
  CLOUD_DATABASES_TOOLS_DATA,
  DEGREE_OPTIONS_DATA
} from '../utils/searchAsYouTypeData';
import SearchAsYouTypeInput from './SearchAsYouTypeInput';
import CountryCodePicker from './CountryCodePicker';

const SKILL_CATEGORIES = [
  {
    key: 'languages',
    label: 'Programming Languages (Comma-separated)',
    placeholder: 'e.g. Python, TypeScript, JavaScript, SQL, Go, Rust, C++, Java...',
    suggestions: PROGRAMMING_LANGUAGES_DATA
  },
  {
    key: 'frameworks',
    label: 'Frameworks, Libraries & Runtime (Comma-separated)',
    placeholder: 'e.g. React, Next.js, FastAPI, Node.js, Spring Boot, PyTorch, Tailwind CSS...',
    suggestions: FRAMEWORKS_LIBRARIES_DATA
  },
  {
    key: 'cloudTools',
    label: 'Cloud, Databases & Developer Tools (Comma-separated)',
    placeholder: 'e.g. AWS, Azure, GCP, Docker, Kubernetes, PostgreSQL, Redis, Git, Linux...',
    suggestions: CLOUD_DATABASES_TOOLS_DATA
  }
];

function parseSkillTokens(rawValue) {
  if (!rawValue) return [];
  return rawValue
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean);
}

export default function ResumeBuilderModal({
  isOpen = true,
  isStandalone = false,
  onClose,
  onAnalyzeResumeText,
  currentUser,
  onOpenAuth
}) {
  const [resume, setResume] = useState(() => {
    return JSON.parse(JSON.stringify(RESUME_TEMPLATES.blank));
  });

  const [activeMobileView, setActiveMobileView] = useState('editor'); // 'editor' | 'preview'
  const [copied, setCopied] = useState(false);
  const [isGeneratingPdf, setIsGeneratingPdf] = useState(false);
  const [activeSection, setActiveSection] = useState('personal'); // 'personal' | 'summary' | 'skills' | 'experience' | 'education' | 'projects'
  const [openSkillCatalog, setOpenSkillCatalog] = useState(null); // 'languages' | 'frameworks' | 'cloudTools' | null
  const [skillCatalogSearch, setSkillCatalogSearch] = useState('');
  const previewRef = useRef(null);

  // Phone international calling code & local number state
  const [phoneCountryCode, setPhoneCountryCode] = useState('+1');
  const [phoneLocalNumber, setPhoneLocalNumber] = useState('');

  // Extract phone code if initial resume already has one
  useEffect(() => {
    if (!resume.personal.phone) {
      setPhoneLocalNumber('');
      return;
    }
    const matched = COUNTRY_CALLING_CODES.find((c) =>
      resume.personal.phone.startsWith(c.code + ' ') || resume.personal.phone.startsWith(c.code)
    );
    if (matched) {
      setPhoneCountryCode(matched.code);
      const remainder = resume.personal.phone.startsWith(matched.code + ' ')
        ? resume.personal.phone.slice(matched.code.length + 1)
        : resume.personal.phone.slice(matched.code.length);
      setPhoneLocalNumber(remainder);
    } else {
      setPhoneLocalNumber(resume.personal.phone);
    }
  }, []);

  // AI Summary Writer Agent state
  const [aiInstruction, setAiInstruction] = useState('');
  const [isAiGenerating, setIsAiGenerating] = useState(false);
  const [aiProposal, setAiProposal] = useState('');
  const [aiRefinements, setAiRefinements] = useState([]);
  const [aiError, setAiError] = useState(null);
  const [aiAuthRequired, setAiAuthRequired] = useState(false);
  const [appliedSummary, setAppliedSummary] = useState(false);

  useEffect(() => {
    if (currentUser && aiAuthRequired) {
      setAiAuthRequired(false);
      setAiError(null);
    }
  }, [currentUser, aiAuthRequired]);

  const handleGenerateAiSummary = async (customPrompt) => {
    const instruction = typeof customPrompt === 'string' ? customPrompt : aiInstruction;
    setIsAiGenerating(true);
    setAiError(null);
    setAiAuthRequired(false);
    localStorage.removeItem('pathfinder_token');
    localStorage.removeItem('pathfinder_user');

    // Collect experience highlights
    const expHighlights = resume.experience
      .filter((e) => e.role || e.company)
      .map((e) => `${e.role || 'Role'} at ${e.company || 'Company'}`);

    const payload = {
      user_instruction: instruction || 'Draft an impactful ATS-optimized summary based on my background.',
      current_summary: resume.summary || '',
      target_title: resume.personal.title || '',
      skills: resume.skills,
      experience_highlights: expHighlights,
      custom_gemini_key: localStorage.getItem('pathfinder_gemini_key') || ''
    };

    try {
      const data = await safeFetchJson('/api/builder/generate-summary', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      }, 'Failed to generate summary');

      if (data.summary) {
        setAiProposal(data.summary);
        setAiRefinements(data.suggested_refinements || []);
      }
    } catch (err) {
      console.error('Summary assistant error:', err);
      setAiError(err.message || 'Failed to generate summary');
      if (err.status === 401) {
        setAiAuthRequired(true);
        if (onOpenAuth) {
          onOpenAuth('login', 'Your session has expired. Please sign in to continue using the AI Summary Writing Assistant.');
        }
      }
    } finally {
      setIsAiGenerating(false);
    }
  };

  const handleApplyAiSummary = () => {
    if (aiProposal) {
      handleSummaryChange(aiProposal);
      setAppliedSummary(true);
      setTimeout(() => setAppliedSummary(false), 2200);
    }
  };

  const handleAppendAiSummary = () => {
    if (aiProposal) {
      const current = resume.summary.trim();
      const updated = current ? `${current} ${aiProposal}` : aiProposal;
      handleSummaryChange(updated);
      setAppliedSummary(true);
      setTimeout(() => setAppliedSummary(false), 2200);
    }
  };

  if (!isOpen) return null;

  // Personal Field Handlers
  const handlePersonalChange = (field, value) => {
    setResume((prev) => ({
      ...prev,
      personal: {
        ...prev.personal,
        [field]: value
      }
    }));
  };

  const handleCountryCodeChange = (codeOrEvent) => {
    const newCode = typeof codeOrEvent === 'string' ? codeOrEvent : codeOrEvent?.target?.value;
    setPhoneCountryCode(newCode);
    const combined = phoneLocalNumber.trim()
      ? (newCode ? `${newCode} ${phoneLocalNumber.trim()}` : phoneLocalNumber.trim())
      : '';
    handlePersonalChange('phone', combined);
  };

  const handlePhoneLocalChange = (e) => {
    const newLocal = e.target.value;
    setPhoneLocalNumber(newLocal);
    const combined = newLocal.trim()
      ? (phoneCountryCode ? `${phoneCountryCode} ${newLocal.trim()}` : newLocal.trim())
      : '';
    handlePersonalChange('phone', combined);
  };

  // Summary Handler
  const handleSummaryChange = (value) => {
    setResume((prev) => ({
      ...prev,
      summary: value
    }));
  };

  // Skills Handlers
  const handleSkillChange = (category, value) => {
    setResume((prev) => ({
      ...prev,
      skills: {
        ...prev.skills,
        [category]: value
      }
    }));
  };

  const handleToggleCatalogSkill = (category, skillName) => {
    const tokens = parseSkillTokens(resume.skills?.[category] || '');
    const targetLower = skillName.toLowerCase();
    const exists = tokens.some((t) => t.toLowerCase() === targetLower);
    const updatedTokens = exists
      ? tokens.filter((t) => t.toLowerCase() !== targetLower)
      : [...tokens, skillName];
    handleSkillChange(category, updatedTokens.join(', '));
  };

  // Experience Handlers
  const handleAddExperience = () => {
    const newExp = {
      id: 'exp-' + Date.now(),
      role: '',
      company: '',
      location: '',
      startDate: '',
      endDate: '',
      bullets: ['']
    };
    setResume((prev) => ({
      ...prev,
      experience: [...prev.experience, newExp]
    }));
  };

  const handleUpdateExperience = (id, field, value) => {
    setResume((prev) => ({
      ...prev,
      experience: prev.experience.map((e) =>
        e.id === id ? { ...e, [field]: value } : e
      )
    }));
  };

  const handleDeleteExperience = (id) => {
    setResume((prev) => ({
      ...prev,
      experience: prev.experience.filter((e) => e.id !== id)
    }));
  };

  const handleAddExpBullet = (expId) => {
    setResume((prev) => ({
      ...prev,
      experience: prev.experience.map((e) =>
        e.id === expId ? { ...e, bullets: [...e.bullets, ''] } : e
      )
    }));
  };

  const handleUpdateExpBullet = (expId, bulletIndex, value) => {
    setResume((prev) => ({
      ...prev,
      experience: prev.experience.map((e) => {
        if (e.id !== expId) return e;
        const newBullets = [...e.bullets];
        newBullets[bulletIndex] = value;
        return { ...e, bullets: newBullets };
      })
    }));
  };

  const handleDeleteExpBullet = (expId, bulletIndex) => {
    setResume((prev) => ({
      ...prev,
      experience: prev.experience.map((e) => {
        if (e.id !== expId) return e;
        const newBullets = e.bullets.filter((_, idx) => idx !== bulletIndex);
        return { ...e, bullets: newBullets.length ? newBullets : [''] };
      })
    }));
  };

  // Education Handlers
  const handleAddEducation = () => {
    const newEdu = {
      id: 'edu-' + Date.now(),
      degree: '',
      institution: '',
      location: '',
      year: '',
      gpa: ''
    };
    setResume((prev) => ({
      ...prev,
      education: [...prev.education, newEdu]
    }));
  };

  const handleUpdateEducation = (id, field, value) => {
    setResume((prev) => ({
      ...prev,
      education: prev.education.map((e) =>
        e.id === id ? { ...e, [field]: value } : e
      )
    }));
  };

  const handleDeleteEducation = (id) => {
    setResume((prev) => ({
      ...prev,
      education: prev.education.filter((e) => e.id !== id)
    }));
  };

  // Project Handlers
  const handleAddProject = () => {
    const newProj = {
      id: 'proj-' + Date.now(),
      name: '',
      technologies: '',
      bullets: ['']
    };
    setResume((prev) => ({
      ...prev,
      projects: [...prev.projects, newProj]
    }));
  };

  const handleUpdateProject = (id, field, value) => {
    setResume((prev) => ({
      ...prev,
      projects: prev.projects.map((p) =>
        p.id === id ? { ...p, [field]: value } : p
      )
    }));
  };

  const handleDeleteProject = (id) => {
    setResume((prev) => ({
      ...prev,
      projects: prev.projects.filter((p) => p.id !== id)
    }));
  };

  const handleAddProjBullet = (projId) => {
    setResume((prev) => ({
      ...prev,
      projects: prev.projects.map((p) =>
        p.id === projId ? { ...p, bullets: [...p.bullets, ''] } : p
      )
    }));
  };

  const handleUpdateProjBullet = (projId, bulletIndex, value) => {
    setResume((prev) => ({
      ...prev,
      projects: prev.projects.map((p) => {
        if (p.id !== projId) return p;
        const newBullets = [...p.bullets];
        newBullets[bulletIndex] = value;
        return { ...p, bullets: newBullets };
      })
    }));
  };

  const handleDeleteProjBullet = (projId, bulletIndex) => {
    setResume((prev) => ({
      ...prev,
      projects: prev.projects.map((p) => {
        if (p.id !== projId) return p;
        const newBullets = p.bullets.filter((_, idx) => idx !== bulletIndex);
        return { ...p, bullets: newBullets.length ? newBullets : [''] };
      })
    }));
  };

  // Action: Benchmark with PathFinder
  const handleAnalyze = () => {
    const formattedText = formatResumeAsText(resume);
    if (!formattedText || formattedText.length < 40) {
      alert('Please fill in your name and core details before analyzing.');
      return;
    }

    if (isStandalone) {
      // Standalone window: save text to localStorage and notify parent window or redirect
      sessionStorage.setItem('pathfinder_pending_analyze', formattedText);
      if (window.opener && !window.opener.closed) {
        try {
          window.opener.postMessage({ type: 'ANALYZE_RESUME', text: formattedText }, window.location.origin);
          window.opener.focus();
          window.close();
          return;
        } catch (e) {
          console.warn('postMessage to opener failed:', e);
        }
      }
      window.location.href = '/?analyze=1';
      return;
    }

    if (onClose) onClose();
    if (onAnalyzeResumeText) {
      onAnalyzeResumeText(formattedText);
    }
  };

  // Direct PDF Download via html2pdf.js
  const handleDownloadPdf = async () => {
    if (!previewRef.current) return;
    if (!resume.personal.fullName?.trim() && !resume.personal.email?.trim()) {
      alert('Please fill in your full name and contact details before downloading your PDF resume.');
      return;
    }
    setIsGeneratingPdf(true);

    try {
      const html2pdfModule = await import('html2pdf.js');
      const html2pdf = html2pdfModule.default || html2pdfModule;
      const element = previewRef.current;
      const cleanName = (resume.personal.fullName || 'Candidate')
        .replace(/[^a-zA-Z0-9_-]/g, '_');
      const filename = `${cleanName}_ATS_Resume.pdf`;

      const options = {
        margin: [8, 8, 8, 8],
        filename: filename,
        image: { type: 'jpeg', quality: 0.98 },
        html2canvas: { scale: 2, useCORS: true, letterRendering: true, backgroundColor: '#ffffff' },
        jsPDF: { unit: 'mm', format: 'a4', orientation: 'portrait' }
      };

      await html2pdf().from(element).set(options).save();
    } catch (err) {
      console.error('html2pdf generation error, falling back to window.print():', err);
      window.print();
    } finally {
      setIsGeneratingPdf(false);
    }
  };

  // Action: Print / PDF
  const handlePrint = () => {
    window.print();
  };

  // Action: Download TXT
  const handleDownloadTxt = () => {
    const text = formatResumeAsText(resume);
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const filename = (resume.personal.fullName || 'Candidate')
      .replace(/[^a-zA-Z0-9_-]/g, '_') + '_ATS_Resume.txt';
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  // Action: Copy Plain Text
  const handleCopyText = async () => {
    const text = formatResumeAsText(resume);
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2200);
    } catch (e) {
      console.error('Copy failed:', e);
    }
  };

  // Contact line items
  const contactItems = [
    resume.personal.email,
    resume.personal.phone,
    resume.personal.location,
    resume.personal.linkedin,
    resume.personal.github,
    resume.personal.portfolio
  ].filter(Boolean);

  const modalContent = (
    <div
      className={`glass-panel modal-card resume-builder-modal ${isStandalone ? 'standalone-builder-view' : ''}`}
      onClick={(e) => e.stopPropagation()}
    >
      {/* Modal Header */}
      <div className="builder-header">
        <div className="builder-header-left">
          {isStandalone && (
            <div
              className="standalone-brand"
              onClick={() => {
                if (window.opener && !window.opener.closed) {
                  window.close();
                } else {
                  window.location.href = '/';
                }
              }}
              style={{
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                marginRight: '14px',
                paddingRight: '14px',
                borderRight: '1px solid rgba(255, 255, 255, 0.12)'
              }}
              title="Return to PathFinder"
            >
              <Compass size={22} color="var(--primary)" />
              <span style={{ fontWeight: 800, fontSize: '1.02rem', letterSpacing: '-0.02em', color: '#ffffff' }}>
                PathFinder
              </span>
            </div>
          )}
          <div className="builder-icon-box">
            <FileText size={20} />
          </div>
          <div>
            <div className="builder-title-row">
              <h3 className="builder-title">ATS Resume Builder</h3>
              <span className="badge badge-accent">Clean Single-Column Format</span>
            </div>
            <p className="builder-subtitle">
              Draft a clear, structured resume designed to highlight your experience and pass recruiter screenings.
            </p>
          </div>
        </div>

        <div className="builder-header-right">
          <button
            type="button"
            className="modal-close-btn"
            onClick={() => {
              if (isStandalone) {
                if (window.opener && !window.opener.closed) {
                  window.close();
                } else {
                  window.location.href = '/';
                }
              } else if (onClose) {
                onClose();
              }
            }}
            title={isStandalone ? "Close Tab / Return Home" : "Close Builder"}
          >
            <X size={18} />
          </button>
        </div>
      </div>

        {/* Mobile View Toggle */}
        <div className="builder-mobile-tabs">
          <button
            type="button"
            className={`builder-tab-btn ${activeMobileView === 'editor' ? 'active' : ''}`}
            onClick={() => setActiveMobileView('editor')}
          >
            <AlignLeft size={15} />
            <span>Edit Information</span>
          </button>
          <button
            type="button"
            className={`builder-tab-btn ${activeMobileView === 'preview' ? 'active' : ''}`}
            onClick={() => setActiveMobileView('preview')}
          >
            <FileText size={15} />
            <span>Live ATS Preview</span>
          </button>
        </div>

        {/* Builder Content: Two-Column Workspace */}
        <div className="builder-workspace">
          {/* Left Column: Form Editor */}
          <div className={`builder-editor-pane ${activeMobileView === 'editor' ? 'mobile-visible' : 'mobile-hidden'}`}>
            {/* Section Navigation Tabs */}
            <div className="builder-section-nav">
              <button
                type="button"
                className={`section-nav-btn ${activeSection === 'personal' ? 'active' : ''}`}
                onClick={() => setActiveSection('personal')}
              >
                <User size={14} />
                <span>Contact</span>
              </button>
              <button
                type="button"
                className={`section-nav-btn ${activeSection === 'summary' ? 'active' : ''}`}
                onClick={() => setActiveSection('summary')}
              >
                <AlignLeft size={14} />
                <span>Summary</span>
              </button>
              <button
                type="button"
                className={`section-nav-btn ${activeSection === 'skills' ? 'active' : ''}`}
                onClick={() => setActiveSection('skills')}
              >
                <Code2 size={14} />
                <span>Skills</span>
              </button>
              <button
                type="button"
                className={`section-nav-btn ${activeSection === 'experience' ? 'active' : ''}`}
                onClick={() => setActiveSection('experience')}
              >
                <Briefcase size={14} />
                <span>Experience ({resume.experience.length})</span>
              </button>
              <button
                type="button"
                className={`section-nav-btn ${activeSection === 'education' ? 'active' : ''}`}
                onClick={() => setActiveSection('education')}
              >
                <GraduationCap size={14} />
                <span>Education ({resume.education.length})</span>
              </button>
              <button
                type="button"
                className={`section-nav-btn ${activeSection === 'projects' ? 'active' : ''}`}
                onClick={() => setActiveSection('projects')}
              >
                <FolderGit2 size={14} />
                <span>Projects ({resume.projects.length})</span>
              </button>
            </div>

            <div className="builder-form-scroll">
              {/* 1. Personal Details */}
              {activeSection === 'personal' && (
                <div className="builder-form-section animate-fade-in">
                  <h4 className="builder-section-heading">Personal & Contact Information</h4>
                  <p className="builder-section-tip">
                    ATS scanners parse the top header line for your full name and contact information.
                  </p>
                  
                  <div className="form-grid-2">
                    <div className="auth-field">
                      <label className="auth-label">Full Name *</label>
                      <input
                        type="text"
                        className="auth-input"
                        placeholder="e.g. Alex Morgan"
                        value={resume.personal.fullName}
                        onChange={(e) => handlePersonalChange('fullName', e.target.value)}
                      />
                    </div>
                    <div className="auth-field">
                      <label className="auth-label">Target Title / Headline (Optional)</label>
                      <input
                        type="text"
                        className="auth-input"
                        placeholder="e.g. Senior Full Stack Engineer"
                        value={resume.personal.title}
                        onChange={(e) => handlePersonalChange('title', e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="form-grid-3">
                    <div className="auth-field">
                      <label className="auth-label">Email Address *</label>
                      <input
                        type="email"
                        className="auth-input"
                        placeholder="alex@example.com"
                        value={resume.personal.email}
                        onChange={(e) => handlePersonalChange('email', e.target.value)}
                      />
                    </div>
                    <div className="auth-field">
                      <label className="auth-label">Phone Number (Optional)</label>
                      <div className="builder-phone-group">
                        <CountryCodePicker
                          value={phoneCountryCode}
                          onChange={handleCountryCodeChange}
                        />
                        <input
                          type="tel"
                          className="auth-input builder-phone-number-input"
                          placeholder="e.g. (555) 234-5678"
                          value={phoneLocalNumber}
                          onChange={handlePhoneLocalChange}
                        />
                      </div>
                    </div>
                    <div className="auth-field">
                      <label className="auth-label">Location (City, Country/State)</label>
                      <input
                        type="text"
                        className="auth-input"
                        placeholder="San Francisco, CA"
                        value={resume.personal.location}
                        onChange={(e) => handlePersonalChange('location', e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="form-grid-3">
                    <div className="auth-field">
                      <label className="auth-label">LinkedIn Profile URL</label>
                      <input
                        type="text"
                        className="auth-input"
                        placeholder="linkedin.com/in/alexmorgan"
                        value={resume.personal.linkedin}
                        onChange={(e) => handlePersonalChange('linkedin', e.target.value)}
                      />
                    </div>
                    <div className="auth-field">
                      <label className="auth-label">GitHub URL</label>
                      <input
                        type="text"
                        className="auth-input"
                        placeholder="github.com/alexmorgan"
                        value={resume.personal.github}
                        onChange={(e) => handlePersonalChange('github', e.target.value)}
                      />
                    </div>
                    <div className="auth-field">
                      <label className="auth-label">Portfolio / Website</label>
                      <input
                        type="text"
                        className="auth-input"
                        placeholder="alexmorgan.dev"
                        value={resume.personal.portfolio}
                        onChange={(e) => handlePersonalChange('portfolio', e.target.value)}
                      />
                    </div>
                  </div>
                </div>
              )}

              {/* 2. Professional Summary */}
              {activeSection === 'summary' && (
                <div className="builder-form-section animate-fade-in">
                  <div className="builder-section-header-row">
                    <div>
                      <h4 className="builder-section-heading">Professional Summary</h4>
                      <p className="builder-section-tip">
                        Write 2 to 4 concise sentences highlighting your core tech competencies, years of experience, and highest impact accomplishments.
                      </p>
                    </div>
                  </div>

                  {/* Summary Writing Assistant Card */}
                  <div className="summary-ai-agent-panel">
                    <div className="ai-agent-header">
                      <div className="ai-agent-badge">
                        <Edit3 size={16} className="ai-sparkle-icon" />
                        <span className="ai-agent-title">Summary Writing Assistant</span>
                      </div>
                      <span className="ai-agent-chip">Writing Assistant</span>
                    </div>

                    <p className="ai-agent-desc">
                      Tell the assistant what you'd like to highlight — your target field, standout strengths, background level, or preferred tone:
                    </p>

                    {/* Custom instruction prompt input */}
                    <div className="ai-agent-input-row">
                      <input
                        type="text"
                        className="auth-input ai-agent-input"
                        placeholder="e.g. Highlight React and cloud architecture skills, tone: direct & confident"
                        value={aiInstruction}
                        onChange={(e) => setAiInstruction(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            handleGenerateAiSummary(aiInstruction);
                          }
                        }}
                      />
                      <button
                        type="button"
                        className="btn-primary ai-agent-generate-btn"
                        onClick={() => handleGenerateAiSummary(aiInstruction)}
                        disabled={isAiGenerating}
                      >
                        {isAiGenerating ? (
                          <>
                            <Loader2 size={15} className="spin-slow" />
                            <span>Drafting...</span>
                          </>
                        ) : (
                          <>
                            <Edit3 size={15} />
                            <span>Draft Summary</span>
                          </>
                        )}
                      </button>
                    </div>

                    {/* Quick suggestion pills */}
                    <div className="ai-quick-prompts">
                      <span className="quick-prompts-label">Quick Angles:</span>
                      <button
                        type="button"
                        className="quick-prompt-btn"
                        onClick={() => {
                          const p = "Draft a professional ATS summary based on my skills, target role, and experience";
                          setAiInstruction(p);
                          handleGenerateAiSummary(p);
                        }}
                      >
                        Based on My Info
                      </button>
                      <button
                        type="button"
                        className="quick-prompt-btn"
                        onClick={() => {
                          const p = "Make it impact-focused with quantifiable achievements and strong action verbs";
                          setAiInstruction(p);
                          handleGenerateAiSummary(p);
                        }}
                      >
                        Impact & Results
                      </button>
                      <button
                        type="button"
                        className="quick-prompt-btn"
                        onClick={() => {
                          const p = "Write for an enthusiastic entry-level / fresher profile with strong technical fundamentals";
                          setAiInstruction(p);
                          handleGenerateAiSummary(p);
                        }}
                      >
                        Entry-Level / Fresher
                      </button>
                      <button
                        type="button"
                        className="quick-prompt-btn"
                        onClick={() => {
                          const p = "Executive and senior technical lead tone emphasizing strategic problem solving and mentoring";
                          setAiInstruction(p);
                          handleGenerateAiSummary(p);
                        }}
                      >
                        Senior & Leadership
                      </button>
                      <button
                        type="button"
                        className="quick-prompt-btn"
                        onClick={() => {
                          const p = "Keep it concise (2 tight, punchy sentences)";
                          setAiInstruction(p);
                          handleGenerateAiSummary(p);
                        }}
                      >
                        Concise (2 Sentences)
                      </button>
                    </div>

                    {/* Output Proposal */}
                    {isAiGenerating && (
                      <div className="ai-generating-loader">
                        <div className="pulse-dot"></div>
                        <span>Drafting your professional summary...</span>
                      </div>
                    )}

                    {aiError && (
                      <div className="ai-error-banner" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                        <span>{aiError}</span>
                        {aiAuthRequired && onOpenAuth && (
                          <button
                            type="button"
                            className="btn-secondary"
                            style={{ padding: '5px 12px', fontSize: '0.78rem' }}
                            onClick={() => onOpenAuth('login', 'Your session has expired. Please sign in to continue using the AI Summary Writing Assistant.')}
                          >
                            <LogIn size={13} />
                            <span>Sign In to Continue</span>
                          </button>
                        )}
                      </div>
                    )}

                    {aiProposal && !isAiGenerating && (
                      <div className="ai-proposal-card animate-fade-in">
                        <div className="ai-proposal-header">
                          <span className="ai-proposal-title">Suggested Draft:</span>
                          <div className="ai-proposal-actions">
                            <button
                              type="button"
                              className="btn-secondary ai-action-btn"
                              onClick={handleApplyAiSummary}
                            >
                              {appliedSummary ? <Check size={14} color="var(--accent-emerald)" /> : <Check size={14} />}
                              <span>{appliedSummary ? 'Applied!' : 'Use This Draft'}</span>
                            </button>
                            <button
                              type="button"
                              className="btn-ghost ai-action-btn"
                              onClick={handleAppendAiSummary}
                              title="Append to existing summary"
                            >
                              <Plus size={14} />
                              <span>Append</span>
                            </button>
                          </div>
                        </div>
                        <p className="ai-proposal-text">{aiProposal}</p>

                        {/* Refinement Suggestions */}
                        {aiRefinements.length > 0 && (
                          <div className="ai-refinements-row">
                            <span className="refinements-label">Try a different angle:</span>
                            {aiRefinements.map((refine, idx) => (
                              <button
                                key={idx}
                                type="button"
                                className="refinement-chip"
                                onClick={() => {
                                  setAiInstruction(refine);
                                  handleGenerateAiSummary(refine);
                                }}
                              >
                                {refine}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Manual Textarea */}
                  <div className="auth-field" style={{ marginTop: 20 }}>
                    <div className="textarea-label-row">
                      <label className="auth-label">Your Current Summary</label>
                      <span className="textarea-metrics-badge">
                        {resume.summary.trim()
                          ? `${resume.summary.trim().split(/\s+/).length} words · ${resume.summary.split(/[.!?]+/).filter(Boolean).length} sentences`
                          : 'Empty (2-4 sentences recommended)'}
                      </span>
                    </div>
                    <textarea
                      className="auth-input"
                      rows={5}
                      placeholder="Write a brief overview of your background, key strengths, and career direction. You can draft freely or use the assistant above for ideas..."
                      value={resume.summary}
                      onChange={(e) => handleSummaryChange(e.target.value)}
                      style={{ resize: 'vertical' }}
                    />
                  </div>
                </div>
              )}

              {/* 3. Technical Skills */}
              {activeSection === 'skills' && (
                <div className="builder-form-section animate-fade-in">
                  <h4 className="builder-section-heading">Technical Skills & Competencies</h4>
                  <p className="builder-section-tip">
                    Type to search across {PROGRAMMING_LANGUAGES_DATA.length + FRAMEWORKS_LIBRARIES_DATA.length + CLOUD_DATABASES_TOOLS_DATA.length}+ languages, frameworks, runtimes, cloud services, databases & developer tools — or click <strong>Browse all</strong> to pick directly.
                  </p>

                  {SKILL_CATEGORIES.map((cat, idx) => {
                    const currentVal = resume.skills?.[cat.key] || '';
                    const selectedTokens = parseSkillTokens(currentVal);
                    const selectedLowerSet = new Set(selectedTokens.map((t) => t.toLowerCase()));
                    const isDrawerOpen = openSkillCatalog === cat.key;
                    const filterLower = skillCatalogSearch.trim().toLowerCase();
                    const filteredCatalog = filterLower
                      ? cat.suggestions.filter((item) => item.toLowerCase().includes(filterLower))
                      : cat.suggestions;

                    return (
                      <div
                        key={cat.key}
                        className="auth-field"
                        style={{ marginBottom: idx < SKILL_CATEGORIES.length - 1 ? 18 : 0 }}
                      >
                        <div className="textarea-label-row" style={{ gap: 8, flexWrap: 'wrap' }}>
                          <label className="auth-label" style={{ marginBottom: 0 }}>{cat.label}</label>
                          <div className="skill-label-actions">
                            {selectedTokens.length > 0 && (
                              <span className="skill-selected-count">
                                {selectedTokens.length} added
                              </span>
                            )}
                            <button
                              type="button"
                              className={`skill-browse-toggle-btn ${isDrawerOpen ? 'active' : ''}`}
                              onClick={() => {
                                setSkillCatalogSearch('');
                                setOpenSkillCatalog(isDrawerOpen ? null : cat.key);
                              }}
                            >
                              <span>{isDrawerOpen ? 'Hide catalog' : `Browse all (${cat.suggestions.length})`}</span>
                              {isDrawerOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                            </button>
                          </div>
                        </div>

                        <SearchAsYouTypeInput
                          isMulti={true}
                          showOnFocus={true}
                          maxSuggestions={300}
                          placeholder={cat.placeholder}
                          value={currentVal}
                          suggestions={cat.suggestions}
                          onChange={(val) => handleSkillChange(cat.key, val)}
                        />

                        {isDrawerOpen && (
                          <div className="skill-catalog-drawer animate-fade-in">
                            <div className="skill-catalog-toolbar">
                              <div className="skill-catalog-search-wrap">
                                <Search size={14} className="skill-catalog-search-icon" />
                                <input
                                  type="text"
                                  className="skill-catalog-search-input"
                                  placeholder={`Search ${cat.suggestions.length} options...`}
                                  value={skillCatalogSearch}
                                  onChange={(e) => setSkillCatalogSearch(e.target.value)}
                                />
                                {skillCatalogSearch && (
                                  <button
                                    type="button"
                                    className="skill-catalog-clear-btn"
                                    onClick={() => setSkillCatalogSearch('')}
                                    title="Clear search"
                                  >
                                    <X size={13} />
                                  </button>
                                )}
                              </div>
                              <span className="skill-catalog-count-label">
                                {filteredCatalog.length} / {cat.suggestions.length}
                              </span>
                            </div>

                            {filteredCatalog.length > 0 ? (
                              <div className="skill-catalog-chips">
                                {filteredCatalog.map((item) => {
                                  const isSelected = selectedLowerSet.has(item.toLowerCase());
                                  return (
                                    <button
                                      key={item}
                                      type="button"
                                      className={`skill-catalog-chip ${isSelected ? 'selected' : ''}`}
                                      onClick={() => handleToggleCatalogSkill(cat.key, item)}
                                    >
                                      {isSelected && <Check size={12} />}
                                      <span>{item}</span>
                                    </button>
                                  );
                                })}
                              </div>
                            ) : (
                              <div className="skill-catalog-empty">
                                No catalog item matching "{skillCatalogSearch}". You can still type it directly in the field above separated by a comma.
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* 4. Work Experience */}
              {activeSection === 'experience' && (
                <div className="builder-form-section animate-fade-in">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                    <div>
                      <h4 className="builder-section-heading" style={{ marginBottom: 2 }}>Work Experience</h4>
                      <p className="builder-section-tip" style={{ margin: 0 }}>
                        Use bullet points with action verbs and quantifiable metrics (% or numbers).
                      </p>
                    </div>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={handleAddExperience}
                      style={{ padding: '6px 12px', fontSize: '0.8rem', gap: 6 }}
                    >
                      <Plus size={14} />
                      <span>Add Job</span>
                    </button>
                  </div>

                  {resume.experience.map((exp, index) => (
                    <div key={exp.id} className="builder-card-item">
                      <div className="card-item-header">
                        <span className="card-item-index">Job #{index + 1}</span>
                        <button
                          type="button"
                          className="btn-ghost icon-only-btn"
                          onClick={() => handleDeleteExperience(exp.id)}
                          title="Delete Job"
                        >
                          <Trash2 size={15} color="var(--accent-rose)" />
                        </button>
                      </div>

                      <div className="form-grid-2">
                        <div className="auth-field">
                          <label className="auth-label">Job Title / Role *</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="Senior Software Engineer"
                            value={exp.role}
                            onChange={(e) => handleUpdateExperience(exp.id, 'role', e.target.value)}
                          />
                        </div>
                        <div className="auth-field">
                          <label className="auth-label">Company Name *</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="CloudScale Technologies"
                            value={exp.company}
                            onChange={(e) => handleUpdateExperience(exp.id, 'company', e.target.value)}
                          />
                        </div>
                      </div>

                      <div className="form-grid-3">
                        <div className="auth-field">
                          <label className="auth-label">Location</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="San Francisco, CA"
                            value={exp.location}
                            onChange={(e) => handleUpdateExperience(exp.id, 'location', e.target.value)}
                          />
                        </div>
                        <div className="auth-field">
                          <label className="auth-label">Start Date</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="2022"
                            value={exp.startDate}
                            onChange={(e) => handleUpdateExperience(exp.id, 'startDate', e.target.value)}
                          />
                        </div>
                        <div className="auth-field">
                          <label className="auth-label">End Date</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="Present (or 2024)"
                            value={exp.endDate}
                            onChange={(e) => handleUpdateExperience(exp.id, 'endDate', e.target.value)}
                          />
                        </div>
                      </div>

                      <div className="bullet-points-section">
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                          <span className="auth-label">Key Achievements & Responsibilities (Bullets)</span>
                          <button
                            type="button"
                            className="btn-ghost"
                            onClick={() => handleAddExpBullet(exp.id)}
                            style={{ padding: '2px 8px', fontSize: '0.75rem', gap: 4 }}
                          >
                            <Plus size={12} />
                            <span>Add Bullet</span>
                          </button>
                        </div>

                        {exp.bullets.map((bullet, bIdx) => (
                          <div key={bIdx} className="bullet-input-row">
                            <span className="bullet-dot">•</span>
                            <input
                              type="text"
                              className="auth-input bullet-input"
                              placeholder="e.g. Spearheaded microservices migration with FastAPI, reducing API latency by 42%."
                              value={bullet}
                              onChange={(e) => handleUpdateExpBullet(exp.id, bIdx, e.target.value)}
                            />
                            {exp.bullets.length > 1 && (
                              <button
                                type="button"
                                className="btn-ghost icon-only-btn"
                                onClick={() => handleDeleteExpBullet(exp.id, bIdx)}
                                title="Remove bullet"
                              >
                                <X size={13} />
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* 5. Education */}
              {activeSection === 'education' && (
                <div className="builder-form-section animate-fade-in">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                    <div>
                      <h4 className="builder-section-heading" style={{ marginBottom: 2 }}>Education</h4>
                      <p className="builder-section-tip" style={{ margin: 0 }}>
                        List your university degrees, colleges, or formal diplomas.
                      </p>
                    </div>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={handleAddEducation}
                      style={{ padding: '6px 12px', fontSize: '0.8rem', gap: 6 }}
                    >
                      <Plus size={14} />
                      <span>Add Degree</span>
                    </button>
                  </div>

                  {resume.education.map((edu, index) => (
                    <div key={edu.id} className="builder-card-item">
                      <div className="card-item-header">
                        <span className="card-item-index">Education #{index + 1}</span>
                        <button
                          type="button"
                          className="btn-ghost icon-only-btn"
                          onClick={() => handleDeleteEducation(edu.id)}
                          title="Delete Degree"
                        >
                          <Trash2 size={15} color="var(--accent-rose)" />
                        </button>
                      </div>

                      <div className="form-grid-2">
                        <div className="auth-field">
                          <label className="auth-label">Degree & Major *</label>
                          <SearchAsYouTypeInput
                            isMulti={false}
                            placeholder="e.g. B.S. in Computer Science or B.Tech"
                            value={edu.degree}
                            suggestions={DEGREE_OPTIONS_DATA}
                            onChange={(val) => handleUpdateEducation(edu.id, 'degree', val)}
                          />
                        </div>
                        <div className="auth-field">
                          <label className="auth-label">University / Institution *</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="University of California, Davis"
                            value={edu.institution}
                            onChange={(e) => handleUpdateEducation(edu.id, 'institution', e.target.value)}
                          />
                        </div>
                      </div>

                      <div className="form-grid-2">
                        <div className="auth-field">
                          <label className="auth-label">Graduation Year</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="2020"
                            value={edu.year}
                            onChange={(e) => handleUpdateEducation(edu.id, 'year', e.target.value)}
                          />
                        </div>
                        <div className="auth-field">
                          <label className="auth-label">GPA or Honors (Optional)</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="3.8 / 4.0 or Magna Cum Laude"
                            value={edu.gpa}
                            onChange={(e) => handleUpdateEducation(edu.id, 'gpa', e.target.value)}
                          />
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* 6. Projects */}
              {activeSection === 'projects' && (
                <div className="builder-form-section animate-fade-in">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                    <div>
                      <h4 className="builder-section-heading" style={{ marginBottom: 2 }}>Key Projects</h4>
                      <p className="builder-section-tip" style={{ margin: 0 }}>
                        Highlight open-source, academic, or portfolio projects demonstrating practical capability.
                      </p>
                    </div>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={handleAddProject}
                      style={{ padding: '6px 12px', fontSize: '0.8rem', gap: 6 }}
                    >
                      <Plus size={14} />
                      <span>Add Project</span>
                    </button>
                  </div>

                  {resume.projects.map((proj, index) => (
                    <div key={proj.id} className="builder-card-item">
                      <div className="card-item-header">
                        <span className="card-item-index">Project #{index + 1}</span>
                        <button
                          type="button"
                          className="btn-ghost icon-only-btn"
                          onClick={() => handleDeleteProject(proj.id)}
                          title="Delete Project"
                        >
                          <Trash2 size={15} color="var(--accent-rose)" />
                        </button>
                      </div>

                      <div className="form-grid-2">
                        <div className="auth-field">
                          <label className="auth-label">Project Name *</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="e.g. Distributed Analytics Platform"
                            value={proj.name}
                            onChange={(e) => handleUpdateProject(proj.id, 'name', e.target.value)}
                          />
                        </div>
                        <div className="auth-field">
                          <label className="auth-label">Technologies Used</label>
                          <input
                            type="text"
                            className="auth-input"
                            placeholder="Python, React, FastAPI, Docker"
                            value={proj.technologies}
                            onChange={(e) => handleUpdateProject(proj.id, 'technologies', e.target.value)}
                          />
                        </div>
                      </div>

                      <div className="bullet-points-section">
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                          <span className="auth-label">Key Highlights / Architecture (Bullets)</span>
                          <button
                            type="button"
                            className="btn-ghost"
                            onClick={() => handleAddProjBullet(proj.id)}
                            style={{ padding: '2px 8px', fontSize: '0.75rem', gap: 4 }}
                          >
                            <Plus size={12} />
                            <span>Add Bullet</span>
                          </button>
                        </div>

                        {proj.bullets.map((bullet, bIdx) => (
                          <div key={bIdx} className="bullet-input-row">
                            <span className="bullet-dot">•</span>
                            <input
                              type="text"
                              className="auth-input bullet-input"
                              placeholder="e.g. Implemented vector similarity search indexing 50,000+ records with <50ms latency."
                              value={bullet}
                              onChange={(e) => handleUpdateProjBullet(proj.id, bIdx, e.target.value)}
                            />
                            {proj.bullets.length > 1 && (
                              <button
                                type="button"
                                className="btn-ghost icon-only-btn"
                                onClick={() => handleDeleteProjBullet(proj.id, bIdx)}
                                title="Remove bullet"
                              >
                                <X size={13} />
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right Column: Live ATS Preview */}
          <div className={`builder-preview-pane ${activeMobileView === 'preview' ? 'mobile-visible' : 'mobile-hidden'}`}>
            <div className="preview-toolbar">
              <div className="preview-toolbar-title">
                <FileText size={15} />
                <span>Live ATS Document Preview</span>
              </div>
              <div className="preview-toolbar-badge">
                <span>Standard Linear Formatting</span>
              </div>
            </div>

            {/* Printable ATS Document Sheet */}
            <div className="preview-sheet-wrapper">
              <div className="printable-ats-resume" ref={previewRef}>
                {/* Header: Name and Title */}
                <div className="ats-header">
                  <h1 className="ats-name" style={{ color: resume.personal.fullName?.trim() ? '#111827' : '#9ca3af' }}>
                    {resume.personal.fullName?.trim() || 'YOUR FULL NAME'}
                  </h1>
                  {resume.personal.title && (
                    <div className="ats-title">{resume.personal.title}</div>
                  )}
                  {contactItems.length > 0 && (
                    <div className="ats-contact">
                      {contactItems.join(' | ')}
                    </div>
                  )}
                </div>

                {contactItems.length === 0 &&
                  !resume.personal.title &&
                  !resume.summary?.trim() &&
                  !resume.skills.languages?.trim() &&
                  !resume.skills.frameworks?.trim() &&
                  !resume.skills.cloudTools?.trim() &&
                  resume.experience.filter((e) => e.role || e.company).length === 0 &&
                  resume.education.filter((e) => e.degree || e.institution).length === 0 &&
                  resume.projects.filter((p) => p.name).length === 0 && (
                    <div style={{ textAlign: 'center', color: '#9ca3af', padding: '40px 20px', fontStyle: 'italic', fontSize: '0.9rem' }}>
                      Start entering your information in the editor on the left to see your live ATS-friendly resume formatted here in real time.
                    </div>
                  )}

                {/* Professional Summary */}
                {resume.summary?.trim() && (
                  <div className="ats-section">
                    <h2 className="ats-section-title">PROFESSIONAL SUMMARY</h2>
                    <p className="ats-paragraph">{resume.summary.trim()}</p>
                  </div>
                )}

                {/* Technical Skills */}
                {(resume.skills.languages?.trim() ||
                  resume.skills.frameworks?.trim() ||
                  resume.skills.cloudTools?.trim()) && (
                  <div className="ats-section">
                    <h2 className="ats-section-title">TECHNICAL SKILLS</h2>
                    <div className="ats-skills-list">
                      {resume.skills.languages?.trim() && (
                        <div className="ats-skill-line">
                          <strong>Programming Languages:</strong> {resume.skills.languages.trim()}
                        </div>
                      )}
                      {resume.skills.frameworks?.trim() && (
                        <div className="ats-skill-line">
                          <strong>Frameworks & Libraries:</strong> {resume.skills.frameworks.trim()}
                        </div>
                      )}
                      {resume.skills.cloudTools?.trim() && (
                        <div className="ats-skill-line">
                          <strong>Cloud, Tools & Platforms:</strong> {resume.skills.cloudTools.trim()}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* Work Experience */}
                {resume.experience.filter((e) => e.role || e.company).length > 0 && (
                  <div className="ats-section">
                    <h2 className="ats-section-title">WORK EXPERIENCE</h2>
                    {resume.experience
                      .filter((e) => e.role || e.company)
                      .map((exp) => (
                        <div key={exp.id} className="ats-entry">
                          <div className="ats-entry-header">
                            <div>
                              <strong className="ats-role">{exp.role || 'Job Role'}</strong>
                              {exp.company && <span className="ats-company"> — {exp.company}</span>}
                            </div>
                            <div className="ats-date">
                              {exp.location ? `${exp.location} | ` : ''}
                              {exp.startDate || ''} – {exp.endDate || 'Present'}
                            </div>
                          </div>
                          {exp.bullets.filter(Boolean).length > 0 && (
                            <ul className="ats-bullets">
                              {exp.bullets.filter(Boolean).map((bullet, bIdx) => (
                                <li key={bIdx}>{bullet}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      ))}
                  </div>
                )}

                {/* Education */}
                {resume.education.filter((e) => e.degree || e.institution).length > 0 && (
                  <div className="ats-section">
                    <h2 className="ats-section-title">EDUCATION</h2>
                    {resume.education
                      .filter((e) => e.degree || e.institution)
                      .map((edu) => (
                        <div key={edu.id} className="ats-entry">
                          <div className="ats-entry-header">
                            <div>
                              <strong className="ats-degree">{edu.degree || 'Degree'}</strong>
                              {edu.institution && (
                                <span className="ats-institution">, {edu.institution}</span>
                              )}
                            </div>
                            <div className="ats-date">{edu.year || ''}</div>
                          </div>
                          {edu.gpa && (
                            <div className="ats-subline">
                              <span>GPA/Honors: {edu.gpa}</span>
                            </div>
                          )}
                        </div>
                      ))}
                  </div>
                )}

                {/* Key Projects */}
                {resume.projects.filter((p) => p.name).length > 0 && (
                  <div className="ats-section">
                    <h2 className="ats-section-title">KEY PROJECTS</h2>
                    {resume.projects
                      .filter((p) => p.name)
                      .map((proj) => (
                        <div key={proj.id} className="ats-entry">
                          <div className="ats-entry-header">
                            <div>
                              <strong className="ats-project-name">{proj.name}</strong>
                              {proj.technologies && (
                                <span className="ats-project-tech"> [{proj.technologies}]</span>
                              )}
                            </div>
                          </div>
                          {proj.bullets.filter(Boolean).length > 0 && (
                            <ul className="ats-bullets">
                              {proj.bullets.filter(Boolean).map((bullet, bIdx) => (
                                <li key={bIdx}>{bullet}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Modal Footer Action Bar */}
        <div className="builder-footer">
          <div className="builder-footer-left">
            <button
              type="button"
              className="btn-primary builder-download-pdf-btn"
              onClick={handleDownloadPdf}
              disabled={isGeneratingPdf}
              title="Download ATS PDF resume directly"
              style={{
                background: 'linear-gradient(135deg, #10b981 0%, #059669 100%)',
                color: '#ffffff',
                border: 'none',
                fontWeight: 600,
                boxShadow: '0 4px 14px rgba(16, 185, 129, 0.35)',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '8px'
              }}
            >
              {isGeneratingPdf ? <Loader2 size={16} className="spin-slow" /> : <Download size={16} />}
              <span>{isGeneratingPdf ? 'Generating PDF...' : 'Download PDF'}</span>
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={handlePrint}
              title="Save or Print as PDF via system dialog"
            >
              <Printer size={15} />
              <span>Print</span>
            </button>
            <button
              type="button"
              className="btn-ghost"
              onClick={handleDownloadTxt}
              title="Download ATS plain-text resume"
            >
              <FileText size={15} />
              <span>Download .TXT</span>
            </button>
            <button
              type="button"
              className="btn-ghost"
              onClick={handleCopyText}
              title="Copy clean plain text"
            >
              {copied ? <Check size={15} color="var(--accent-emerald)" /> : <Copy size={15} />}
              <span>{copied ? 'Copied Text!' : 'Copy Text'}</span>
            </button>
          </div>

          <div className="builder-footer-right">
            <button
              type="button"
              className="btn-primary"
              onClick={handleAnalyze}
              style={{ padding: '10px 22px', gap: 8, fontSize: '0.92rem' }}
            >
              <Compass size={16} />
              <span>Benchmark with PathFinder</span>
              <ArrowRight size={16} />
            </button>
          </div>
        </div>
      </div>
  );

  if (isStandalone) {
    return (
      <div className="resume-builder-standalone-page animate-fade-in">
        {modalContent}
      </div>
    );
  }

  return (
    <div className="modal-overlay animate-fade-in" onClick={onClose} style={{ zIndex: 120 }}>
      {modalContent}
    </div>
  );
}

