import { useState, useEffect } from 'react';
import { skillApi, type SkillDTO, type CategoryDTO } from '../api/skill';
import { historyApi, type ResumeListItem } from '../api/history';
import { knowledgeBaseApi, type KnowledgeBaseItem } from '../api/knowledgebase';
import { getSkillIcon } from '../utils/skillIcons';
import { loadInterviewPreferences } from '../utils/interviewPreferences';

export type InterviewMode = 'text' | 'voice';
export type Difficulty = 'junior' | 'mid' | 'senior';

export const DIFFICULTY_OPTIONS: { value: Difficulty; label: string; desc: string }[] = [
  { value: 'junior', label: '校招', desc: '0-1 年' },
  { value: 'mid', label: '中级', desc: '1-3 年' },
  { value: 'senior', label: '高级', desc: '3 年+' },
];

export const CUSTOM_SKILL_ID = 'custom';
export const DEFAULT_SKILL_ID = 'java-backend';
export const DEFAULT_LLM_PROVIDER = 'dashscope';
export const MIN_JD_LENGTH = 50;

export interface InterviewConfigState {
  mode: InterviewMode;
  skillId: string;
  difficulty: Difficulty;
  skills: SkillDTO[];
  loadingSkills: boolean;
  showMore: boolean;
  resumeId: number | undefined;
  resumes: ResumeListItem[];
  llmProvider: string;
  questionCount: number;
  plannedDuration: number;
  customJdText: string;
  parsedCustomJdText: string;
  customCategories: CategoryDTO[];
  parsingJd: boolean;
  jdNeedsReparse: boolean;
  isCustomStartDisabled: boolean;
  knowledgeBaseIds: number[];
  availableKBs: KnowledgeBaseItem[];
}

export function useInterviewConfig(options?: {
  defaultMode?: InterviewMode;
  defaultResumeId?: number;
  autoLoad?: boolean;
}) {
  const { defaultMode = 'text', defaultResumeId, autoLoad = true } = options ?? {};
  const preferences = loadInterviewPreferences();

  const [mode, setMode] = useState<InterviewMode>(defaultMode);
  const [skillId, setSkillId] = useState(DEFAULT_SKILL_ID);
  const [difficulty, setDifficulty] = useState<Difficulty>('mid');
  const [skills, setSkills] = useState<SkillDTO[]>([]);
  const [loadingSkills, setLoadingSkills] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const [resumeId, setResumeId] = useState<number | undefined>(undefined);
  const [resumes, setResumes] = useState<ResumeListItem[]>([]);
  const [questionCount, setQuestionCount] = useState<number>(6);
  const [plannedDuration, setPlannedDuration] = useState(30);
  const [llmProvider, setLlmProvider] = useState(preferences.defaultLlmProvider);
  const [customJdText, setCustomJdText] = useState('');
  const [parsedCustomJdText, setParsedCustomJdText] = useState('');
  const [customCategories, setCustomCategories] = useState<CategoryDTO[]>([]);
  const [parsingJd, setParsingJd] = useState(false);
  const [knowledgeBaseIds, setKnowledgeBaseIds] = useState<number[]>([]);
  const [availableKBs, setAvailableKBs] = useState<KnowledgeBaseItem[]>([]);

  const isCustomSkill = skillId === CUSTOM_SKILL_ID;
  const jdNeedsReparse = parsedCustomJdText.length > 0 && customJdText !== parsedCustomJdText;
  const isCustomStartDisabled = isCustomSkill
    && (customCategories.length === 0 || jdNeedsReparse || parsingJd);

  const loadSkills = async () => {
    setLoadingSkills(true);
    try {
      const data = await skillApi.listSkills();
      setSkills(data);
      return data;
    } catch (err) {
      console.error('Failed to load skills:', err);
      return [];
    } finally {
      setLoadingSkills(false);
    }
  };

  const loadResumes = async () => {
    try {
      const data = await historyApi.getResumes();
      setResumes(data);
    } catch (err) {
      console.error('Failed to load resumes:', err);
    }
  };

  const loadKnowledgeBases = async () => {
    try {
      const data = await knowledgeBaseApi.getAllKnowledgeBases(undefined, 'COMPLETED');
      setAvailableKBs(data);
    } catch (err) {
      console.error('Failed to load knowledge bases:', err);
    }
  };

  const handleParseJd = async () => {
    if (!customJdText || customJdText.length < MIN_JD_LENGTH) {
      alert(`JD 内容太少（至少 ${MIN_JD_LENGTH} 字），请补充后重试`);
      return;
    }
    setParsingJd(true);
    try {
      const categories = await skillApi.parseJd(customJdText);
      setCustomCategories(categories);
      setParsedCustomJdText(customJdText);
    } catch {
      alert('JD 解析失败，请重试或选择预设主题');
    } finally {
      setParsingJd(false);
    }
  };

  useEffect(() => {
    if (autoLoad) {
      setMode(defaultMode);
      if (defaultResumeId != null) {
        setResumeId(defaultResumeId);
        setShowMore(true);
      }
      loadSkills();
      loadResumes();
      loadKnowledgeBases();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoLoad, defaultMode, defaultResumeId]);

  return {
    // State
    mode, setMode,
    skillId, setSkillId,
    difficulty, setDifficulty,
    skills, setSkills,
    loadingSkills,
    showMore, setShowMore,
    resumeId, setResumeId,
    resumes,
    questionCount, setQuestionCount,
    plannedDuration, setPlannedDuration,
    llmProvider, setLlmProvider,
    customJdText, setCustomJdText,
    parsedCustomJdText,
    customCategories,
    parsingJd,
    jdNeedsReparse,
    isCustomStartDisabled,
    isCustomSkill,
    // Actions
    loadSkills,
    loadResumes,
    handleParseJd,
    loadKnowledgeBases,
    // KB state
    knowledgeBaseIds, setKnowledgeBaseIds,
    availableKBs,
    // Helpers
    getSkillIcon,
    get selectedSkill() { return skills.find(s => s.id === skillId); },
  };
}
