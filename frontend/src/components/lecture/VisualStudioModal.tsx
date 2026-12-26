import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Download,
  Image as ImageIcon,
  Layers,
  LayoutGrid,
  Loader2,
  Maximize2,
  Plus,
  Sparkles,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../../api';
import type {
  LectureBlock,
  LectureMediaPresets,
  LecturePlan,
  LectureVisualAsset,
} from '../../types';
import { ConfirmModal } from '../ConfirmModal';
import { LxSkeleton } from '../ui/LxPrimitives';

interface VisualStudioModalProps {
  open: boolean;
  onClose: () => void;
  plan: LecturePlan | null;
  focusedBlockId: string | null;
  initialTab?: 'image' | 'infographic' | 'addon';
  canEdit: boolean;
  onInsertAssetToBlock: (asset: LectureVisualAsset, blockId: string | null) => void;
  onAssetsUpdated: (assets: LectureVisualAsset[]) => void;
  onPlanUpdated: (plan: LecturePlan, addedBlock?: LectureBlock) => void;
  onToast: (msg: string) => void;
}

const FALLBACK_PRESETS: LectureMediaPresets = {
  presets: [
    { id: 'cover_banner', label: '강의 대표 표지', ratio: '16:9', width: 1280, height: 720, desc: '슬라이드·강의안 상단 와이드 표지' },
    { id: 'scripture_card', label: '말씀 · 묵상 카드뉴스', ratio: '1:1', width: 1080, height: 1080, desc: '정사각형 묵상·성경구절 카드' },
    { id: 'key_quote_card', label: '핵심 문장 인용 카드', ratio: '4:5', width: 1080, height: 1350, desc: '모바일·카톡 최적화 세로 카드' },
    { id: 'promo_poster', label: '강의 홍보 포스터', ratio: '3:4', width: 1080, height: 1440, desc: '주보·단톡방·게시판용 포스터' },
    { id: 'diagram_visual', label: '핵심 개념 시각 도해', ratio: '16:9', width: 1280, height: 720, desc: '논지 흐름 3~4단계 시각 도해' },
    { id: 'weekly_challenge', label: '한 주간 실천 카드', ratio: '4:5', width: 1080, height: 1350, desc: '수강생 실천 체크리스트 카드' },
  ],
  styles: [
    { id: 'swiss_line', label: '스위스 에디토리얼', tagline: '그리드·비대칭 색면·건축적 선', bg: '#F7F5F0', surface: '#FFFFFF', ink: '#14181F', muted: '#565E6A', accent: '#1E3A5F', accent_soft: '#DCE5F0' },
    { id: 'watercolor', label: '따뜻한 수채화', tagline: '은은한 물감 번짐·코튼지 질감', bg: '#FBF6EC', surface: '#FFFDF8', ink: '#2B221B', muted: '#6D5B4C', accent: '#9A5B36', accent_soft: '#F1DFC7' },
    { id: 'fine_art', label: '클래식 명화풍', tagline: '깊은 명암·촛불 조명·금빛 액자', bg: '#13161C', surface: '#1C212A', ink: '#F6F1E7', muted: '#BDB6A7', accent: '#D4AE6A', accent_soft: '#2F2A20' },
    { id: 'warm_photo', label: '자연광 사진풍', tagline: '창가 햇살 사선·보케·유리 카드', bg: '#EAEBE4', surface: '#FFFFFF', ink: '#1C2420', muted: '#525D56', accent: '#345947', accent_soft: '#D3E1D8' },
    { id: 'woodcut', label: '고전 판화 · 에칭', tagline: '앤티크 양피지·해칭·고전 장서표', bg: '#F1EBE0', surface: '#F8F4EC', ink: '#1E1812', muted: '#5E5143', accent: '#6E3526', accent_soft: '#E5D5C8' },
    { id: 'clean_vector', label: '정갈한 벡터', tagline: '바우하우스 기하학·산뜻한 면 분할', bg: '#F2F5F9', surface: '#FFFFFF', ink: '#122030', muted: '#4C5E72', accent: '#0F4C81', accent_soft: '#DAE7F4' },
  ],
  infographic_templates: [],
  infographic_palettes: [],
  creative_addons: [
    { id: 'quiz_pack', label: '복습 퀴즈 5문항', desc: '객관식·단답형 퀴즈와 정답 해설 블록 추가' },
    { id: 'faq_prep', label: '예상 질문 · 오해 바로잡기', desc: '청중 질문 3~4개와 원문 근거 답변 블록 추가' },
    { id: 'icebreaker_pack', label: '도입 아이스브레이킹 3선', desc: '첫 5분 분위기를 여는 활동·질문 블록 추가' },
    { id: 'speech_3min', label: '3분 핵심 요약 대본', desc: '오프닝·홍보·마무리용 구어체 대본 블록 추가' },
  ],
};

function getAssetAspectStyle(ast: LectureVisualAsset): React.CSSProperties {
  let num = 16;
  let den = 10;
  if (ast.width > 0 && ast.height > 0) {
    num = ast.width;
    den = ast.height;
  } else if (ast.ratio && ast.ratio.includes(':')) {
    const [a, b] = ast.ratio.split(':').map((x) => Number(x.trim()));
    if (a > 0 && b > 0) {
      num = a;
      den = b;
    }
  }
  const ratio = num / den;
  const clamped = Math.max(0.68, Math.min(1.85, ratio));
  return { aspectRatio: `${clamped.toFixed(3)} / 1` };
}

const PresetRatioThumb: React.FC<{ presetId: string; ratio: string; active: boolean }> = ({
  presetId,
  ratio,
  active,
}) => {
  const frameSize =
    ratio === '16:9'
      ? 'w-[42px] h-[24px]'
      : ratio === '1:1'
        ? 'w-[30px] h-[30px]'
        : ratio === '4:5'
          ? 'w-[26px] h-[33px]'
          : 'w-[25px] h-[34px]';
  const strokeCls = active
    ? 'border-[var(--lx-accent)] bg-lx-elevated shadow-sm'
    : 'border-lx-border-strong/60 bg-lx-elevated/90';
  const barCls = active ? 'bg-[var(--lx-accent)]' : 'bg-lx-muted/55';
  const barSoftCls = active ? 'bg-[var(--lx-accent)]/35' : 'bg-lx-muted/25';

  return (
    <div className="flex h-[38px] w-[46px] shrink-0 items-center justify-center rounded-md bg-lx-rail/80">
      <div className={`relative flex flex-col overflow-hidden rounded-[3px] border-[1.5px] p-[3px] transition ${frameSize} ${strokeCls}`}>
        {presetId === 'promo_poster' ? (
          <>
            <div className={`h-[44%] w-full rounded-[1px] ${barCls}`} />
            <div className={`mt-[3px] h-[2px] w-[80%] rounded-full ${barCls}`} />
            <div className={`mt-[2px] h-[2px] w-[60%] rounded-full ${barSoftCls}`} />
            <div className={`mt-auto h-[22%] w-full rounded-[1px] ${barSoftCls}`} />
          </>
        ) : presetId === 'diagram_visual' ? (
          <div className="flex h-full items-center gap-[2px]">
            <div className={`h-[68%] flex-1 rounded-[1px] ${barSoftCls}`} />
            <div className={`h-[68%] flex-1 rounded-[1px] ${barCls} opacity-75`} />
            <div className={`h-[68%] flex-1 rounded-[1px] ${barSoftCls}`} />
          </div>
        ) : presetId === 'cover_banner' ? (
          <div className="flex h-full items-center gap-[3px]">
            <div className="flex flex-1 flex-col gap-[2px]">
              <div className={`h-[3px] w-[85%] rounded-full ${barCls}`} />
              <div className={`h-[2px] w-[60%] rounded-full ${barSoftCls}`} />
            </div>
            <div className={`h-[78%] w-[34%] rounded-[1px] ${barSoftCls}`} />
          </div>
        ) : presetId === 'weekly_challenge' ? (
          <div className="flex h-full flex-col gap-[2px]">
            <div className={`h-[20%] w-full rounded-[1px] ${barCls}`} />
            <div className={`h-[18%] w-full rounded-[1px] ${barSoftCls}`} />
            <div className={`h-[18%] w-full rounded-[1px] ${barSoftCls}`} />
            <div className={`h-[18%] w-full rounded-[1px] ${barSoftCls}`} />
          </div>
        ) : presetId === 'scripture_card' ? (
          <div className="flex h-full flex-col items-center justify-center gap-[2.5px]">
            <div className={`h-[4px] w-[4px] rounded-full ${barCls}`} />
            <div className={`h-[2px] w-[78%] rounded-full ${barCls}`} />
            <div className={`h-[2px] w-[60%] rounded-full ${barSoftCls}`} />
          </div>
        ) : (
          <div className="flex h-full flex-col justify-between">
            <div className={`h-[2px] w-[55%] rounded-full ${barCls}`} />
            <div className={`border-l-2 pl-[2px] ${active ? 'border-[var(--lx-accent)]' : 'border-lx-muted/50'}`}>
              <div className={`h-[2px] w-[85%] rounded-full ${barCls}`} />
              <div className={`mt-[2px] h-[2px] w-[65%] rounded-full ${barSoftCls}`} />
            </div>
            <div className={`h-[1.5px] w-full rounded-full ${barSoftCls}`} />
          </div>
        )}
      </div>
    </div>
  );
};

const StyleSwatchPreview: React.FC<{
  styleId: string;
  bg: string;
  accent: string;
  accentSoft: string;
}> = ({ styleId, bg, accent, accentSoft }) => {
  if (styleId === 'fine_art') {
    return (
      <div
        className="relative h-[28px] w-[38px] shrink-0 overflow-hidden rounded-[4px] border border-[#D4AE6A]/60"
        style={{ background: 'radial-gradient(circle at 70% 28%, rgba(229,185,106,0.48), #14171D 76%)' }}
      >
        <div className="absolute inset-[3px] border border-[#D4AE6A]/55" />
      </div>
    );
  }
  if (styleId === 'watercolor') {
    return (
      <div
        className="relative h-[28px] w-[38px] shrink-0 overflow-hidden rounded-[4px] border border-black/10"
        style={{
          background: `radial-gradient(circle at 78% 22%, ${accentSoft} 0%, transparent 62%), radial-gradient(circle at 20% 82%, ${accent}55 0%, transparent 64%), ${bg}`,
        }}
      />
    );
  }
  if (styleId === 'warm_photo') {
    return (
      <div
        className="relative h-[28px] w-[38px] shrink-0 overflow-hidden rounded-[4px] border border-black/10"
        style={{
          background: `linear-gradient(135deg, #FFF3D8 0%, #D3DFD5 55%, ${accent}66 100%)`,
        }}
      >
        <div className="absolute -top-1 left-2 h-10 w-3 rotate-[24deg] bg-white/55 blur-[1px]" />
        <div className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-white/70" />
      </div>
    );
  }
  if (styleId === 'woodcut') {
    return (
      <div
        className="relative h-[28px] w-[38px] shrink-0 overflow-hidden rounded-[2px] border-[1.5px] border-[#1E1812]/65"
        style={{
          backgroundImage: `repeating-linear-gradient(45deg, ${accent}22, ${accent}22 2px, transparent 2px, transparent 5px)`,
          backgroundColor: bg,
        }}
      >
        <div className="absolute inset-[3px] border border-[#6E3526]/55 bg-[#F8F4EC]/75" />
      </div>
    );
  }
  if (styleId === 'clean_vector') {
    return (
      <div
        className="relative h-[28px] w-[38px] shrink-0 overflow-hidden rounded-[5px] border border-black/10"
        style={{ backgroundColor: bg }}
      >
        <div className="absolute left-0 right-0 top-0 h-[4px]" style={{ backgroundColor: accent }} />
        <div className="absolute -bottom-2 -right-1 h-5 w-6 rounded-tl-full bg-[#E8DEC8]" />
        <div className="absolute right-2 top-2 h-2 w-2 rounded-full" style={{ backgroundColor: accent, opacity: 0.7 }} />
      </div>
    );
  }
  // swiss_line
  return (
    <div
      className="relative h-[28px] w-[38px] shrink-0 overflow-hidden rounded-[2px] border border-black/15"
      style={{ backgroundColor: bg }}
    >
      <div className="absolute bottom-0 left-0 top-0 w-[5px]" style={{ backgroundColor: accent }} />
      <div className="absolute bottom-2 left-2.5 right-2 h-[1.5px] bg-black/20" />
      <div className="absolute right-1.5 top-1.5 h-3 w-3 rounded-full border border-black/25" style={{ backgroundColor: accentSoft }} />
    </div>
  );
};

export const VisualStudioModal: React.FC<VisualStudioModalProps> = ({
  open,
  onClose,
  plan,
  focusedBlockId,
  initialTab = 'image',
  canEdit,
  onInsertAssetToBlock,
  onAssetsUpdated,
  onPlanUpdated,
  onToast,
}) => {
  const [tab, setTab] = useState<'image' | 'infographic' | 'addon'>(initialTab);
  const [presets, setPresets] = useState<LectureMediaPresets>(FALLBACK_PRESETS);
  const [assets, setAssets] = useState<LectureVisualAsset[]>([]);
  const [presetId, setPresetId] = useState('cover_banner');
  const [styleId, setStyleId] = useState('swiss_line');
  const [customTitle, setCustomTitle] = useState('');
  const [customSubtitle, setCustomSubtitle] = useState('');
  const [customBody, setCustomBody] = useState('');
  const [customPrompt, setCustomPrompt] = useState('');
  const [useAi, setUseAi] = useState(true);
  const [busyGen, setBusyGen] = useState(false);
  const [busyBatch, setBusyBatch] = useState(false);
  const [busyUpload, setBusyUpload] = useState(false);
  const [showCustomOptions, setShowCustomOptions] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<LectureVisualAsset | null>(null);
  const [lightboxAsset, setLightboxAsset] = useState<LectureVisualAsset | null>(null);
  const [lightboxZoom, setLightboxZoom] = useState<'fit' | '100' | '150'>('fit');

  // Infographic 8x4 state
  const [igTemplate, setIgTemplate] = useState('academy_quadrant');
  const [igPalette, setIgPalette] = useState('navy');
  const [igHtml, setIgHtml] = useState('');
  const [igLoading, setIgLoading] = useState(false);
  const [igIllustBusy, setIgIllustBusy] = useState(false);

  // Addon state
  const [addonBusy, setAddonBusy] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) setTab(initialTab);
  }, [open, initialTab]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (lightboxAsset) {
          setLightboxAsset(null);
        } else if (!deleteTarget) {
          onClose();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, deleteTarget, lightboxAsset, onClose]);

  const loadData = useCallback(async () => {
    if (!plan) return;
    const [mRes, aRes] = await Promise.all([
      api.lectureGetMediaPresets().catch(() => FALLBACK_PRESETS),
      api.lectureListAssets(plan.id).catch(() => ({ assets: plan.visual_assets || [] })),
    ]);
    setPresets({
      ...FALLBACK_PRESETS,
      ...mRes,
      presets: mRes.presets?.length ? mRes.presets : FALLBACK_PRESETS.presets,
      styles: mRes.styles?.length ? mRes.styles : FALLBACK_PRESETS.styles,
      creative_addons: mRes.creative_addons?.length ? mRes.creative_addons : FALLBACK_PRESETS.creative_addons,
    });
    if (mRes.infographic_templates?.length) {
      setIgTemplate((cur) =>
        mRes.infographic_templates.some((t) => t.id === cur) ? cur : mRes.infographic_templates[0].id
      );
    }
    if (mRes.infographic_palettes?.length) {
      setIgPalette((cur) =>
        mRes.infographic_palettes.some((p) => p.id === cur) ? cur : mRes.infographic_palettes[0].id
      );
    }
    setAssets(aRes.assets || []);
  }, [plan]);

  useEffect(() => {
    if (open && plan) {
      void loadData();
    }
  }, [open, plan?.id, loadData]);

  const loadInfographicPreview = useCallback(async () => {
    if (!plan) return;
    setIgLoading(true);
    try {
      const res = await api.lectureGetInfographicHtml(plan.id, igTemplate, igPalette);
      setIgHtml(res.html || '');
    } catch {
      setIgHtml('');
    } finally {
      setIgLoading(false);
    }
  }, [plan, igTemplate, igPalette]);

  useEffect(() => {
    if (open && plan && tab === 'infographic') {
      void loadInfographicPreview();
    }
  }, [open, plan?.id, tab, igTemplate, igPalette, loadInfographicPreview]);

  if (!open || !plan) return null;

  const handleGenerate = async () => {
    if (!canEdit) return;
    setBusyGen(true);
    try {
      const res = await api.lectureGenerateAsset(plan.id, {
        preset_id: presetId,
        style_id: styleId,
        custom_title: customTitle.trim(),
        custom_subtitle: customSubtitle.trim(),
        custom_body: customBody.trim(),
        custom_prompt: customPrompt.trim(),
        use_ai: useAi,
      });
      const next = [res.asset, ...assets];
      setAssets(next);
      onAssetsUpdated(next);
      onToast(
        res.asset.engine.startsWith('offline')
          ? '에디토리얼 고해상도 이미지를 생성했습니다 (오프라인 0원).'
          : `AI 이미지(${res.asset.engine})를 생성했습니다.`
      );
    } catch (e) {
      onToast(e instanceof Error ? e.message : '이미지 생성에 실패했습니다.');
    } finally {
      setBusyGen(false);
    }
  };

  const handleBatchGenerate = async () => {
    if (!plan || !canEdit || busyBatch || busyGen) return;
    setBusyBatch(true);
    try {
      const res = await api.lectureBatchGenerateAssets(plan.id, {
        style_id: styleId,
        use_ai: useAi,
        max_blocks: 5,
        overwrite: false,
      });
      setAssets(res.assets);
      onAssetsUpdated(res.assets);
      onPlanUpdated(res.plan);
      onToast(
        res.created_count > 0
          ? `${res.created_count}개 핵심 블록에 맞춤 이미지를 생성·배치했습니다.`
          : '이미 모든 핵심 블록에 이미지가 연결되어 있습니다.'
      );
    } catch (e) {
      onToast(e instanceof Error ? e.message : '일괄 이미지 생성에 실패했습니다.');
    } finally {
      setBusyBatch(false);
    }
  };

  const handleUploadFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !canEdit) return;
    setBusyUpload(true);
    try {
      const res = await api.lectureUploadAsset(plan.id, file, customTitle.trim());
      const next = [res.asset, ...assets];
      setAssets(next);
      onAssetsUpdated(next);
      onToast(`${file.name} 이미지를 강의 자산에 저장했습니다.`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '이미지 업로드에 실패했습니다.');
    } finally {
      setBusyUpload(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      await api.lectureDeleteAsset(plan.id, deleteTarget.id);
      const next = assets.filter((a) => a.id !== deleteTarget.id);
      setAssets(next);
      onAssetsUpdated(next);
      onToast('이미지 자산을 삭제했습니다.');
    } catch {
      onToast('이미지 삭제에 실패했습니다.');
    } finally {
      setDeleteTarget(null);
    }
  };

  const handleGenerateAddon = async (addonId: string, label: string) => {
    if (!canEdit) return;
    setAddonBusy(addonId);
    try {
      const res = await api.lectureAddCreativeAddon(plan.id, addonId, useAi);
      onPlanUpdated(res.plan, res.block);
      onToast(`'${label}' 블록을 강의안 맨 아래에 추가했습니다.`);
    } catch (e) {
      onToast(e instanceof Error ? e.message : '확장 콘텐츠 생성에 실패했습니다.');
    } finally {
      setAddonBusy(null);
    }
  };

  const handleDownloadAsset = (asset: LectureVisualAsset) => {
    const a = document.createElement('a');
    a.href = `${asset.url}?download=1`;
    a.download = `${asset.title || asset.id}.png`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-3 sm:p-5"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="lx-visual-studio-title"
        onClick={(e) => e.stopPropagation()}
        className="modal-enter flex max-h-[90vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-lx-border bg-lx-elevated text-lx-ink shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-lx-border bg-lx-rail px-5 py-3.5">
          <div>
            <h2 id="lx-visual-studio-title" className="font-serif text-[18px] font-bold tracking-[-0.02em]">
              비주얼 · 창작 제작실
            </h2>
            <p className="text-[11.5px] text-lx-muted">
              강의 표지·카드뉴스·포스터·시각 도해·8종 인포그래픽 및 확장 콘텐츠를 한곳에서 만듭니다.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <label className="hidden cursor-pointer items-center gap-1.5 rounded-lg border border-lx-border bg-lx-elevated px-2.5 py-1 text-[11.5px] font-medium text-lx-ink-2 sm:inline-flex">
              <input
                type="checkbox"
                checked={useAi}
                onChange={(e) => setUseAi(e.target.checked)}
                className="accent-[var(--lx-accent)]"
              />
              AI 생성 우선 (미설정 시 오프라인 0원)
            </label>
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="rounded-lg p-1.5 text-lx-muted hover:bg-lx-hover hover:text-lx-ink"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Tab Bar */}
        <div className="flex items-center gap-1 border-b border-lx-border bg-lx-surface px-5 py-2">
          {(
            [
              ['image', '이미지 · 카드뉴스 제작', ImageIcon],
              ['infographic', '8종 인포그래픽 · 4종 팔레트', LayoutGrid],
              ['addon', '강의 확장 콘텐츠', Sparkles],
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12px] font-semibold transition ${
                tab === id
                  ? 'bg-lx-ink text-lx-elevated'
                  : 'text-lx-ink-2 hover:bg-lx-hover'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{label}</span>
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {tab === 'image' && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
              {/* Left: Controls */}
              <div className="space-y-4 lg:col-span-5">
                {!canEdit && (
                  <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-900 dark:border-amber-700/40 dark:bg-amber-950/30 dark:text-amber-200">
                    팀 공유 강의안은 읽기 전용입니다. 이미지를 새로 만들려면 먼저 내 작업실로 복제하세요.
                  </div>
                )}

                <div>
                  <div className="mb-1.5 text-[12px] font-semibold text-lx-ink-2">1. 이미지 유형 · 비율 선택</div>
                  <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                    {presets.presets.map((p) => {
                      const active = presetId === p.id;
                      return (
                        <button
                          key={p.id}
                          type="button"
                          onClick={() => setPresetId(p.id)}
                          className={`lx-focus-ring flex items-start gap-2.5 rounded-xl border p-2.5 text-left transition ${
                            active
                              ? 'border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-ink'
                              : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:bg-lx-hover'
                          }`}
                        >
                          <PresetRatioThumb presetId={p.id} ratio={p.ratio} active={active} />
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center justify-between gap-1">
                              <span className="truncate text-[12px] font-semibold">{p.label}</span>
                              <span className="shrink-0 rounded bg-lx-rail px-1.5 py-0.5 font-mono text-[11.5px] text-lx-muted">
                                {p.ratio}
                              </span>
                            </div>
                            <div className="mt-0.5 text-[11.5px] leading-snug text-lx-muted">{p.desc}</div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <div className="mb-1.5 text-[12px] font-semibold text-lx-ink-2">2. 아트 스타일 선택</div>
                  <div className="grid grid-cols-2 gap-1.5">
                    {presets.styles.map((s) => {
                      const active = styleId === s.id;
                      return (
                        <button
                          key={s.id}
                          type="button"
                          onClick={() => setStyleId(s.id)}
                          className={`lx-focus-ring flex items-center gap-2 rounded-xl border px-2.5 py-2 text-left transition ${
                            active
                              ? 'border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-ink'
                              : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:bg-lx-hover'
                          }`}
                        >
                          <StyleSwatchPreview
                            styleId={s.id}
                            bg={s.bg}
                            accent={s.accent}
                            accentSoft={s.accent_soft}
                          />
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-[12px] font-semibold">{s.label}</div>
                            {s.tagline && (
                              <div className="truncate text-[11.5px] text-lx-muted">{s.tagline}</div>
                            )}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {(() => {
                  const customCount = [customTitle, customSubtitle, customBody, customPrompt].filter(
                    (v) => v.trim().length > 0
                  ).length;
                  return (
                    <div className="rounded-xl border border-lx-border bg-lx-surface/70">
                      <button
                        type="button"
                        onClick={() => setShowCustomOptions((prev) => !prev)}
                        aria-expanded={showCustomOptions}
                        className="lx-focus-ring flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-left transition hover:bg-lx-hover"
                      >
                        <div className="flex min-w-0 items-center gap-2">
                          <span className="text-[12px] font-semibold text-lx-ink-2">
                            세부 문구 · 배경 분위기 직접 지정
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-2 py-0.5 text-[11.5px] font-medium ${
                              customCount > 0
                                ? 'bg-lx-accent-soft text-lx-accent'
                                : 'bg-lx-rail text-lx-muted'
                            }`}
                          >
                            {customCount > 0 ? `${customCount}개 입력됨` : '선택 · 자동 반영'}
                          </span>
                        </div>
                        {showCustomOptions ? (
                          <ChevronUp className="h-4 w-4 shrink-0 text-lx-muted" />
                        ) : (
                          <ChevronDown className="h-4 w-4 shrink-0 text-lx-muted" />
                        )}
                      </button>
                      {showCustomOptions && (
                        <div className="space-y-2 border-t border-lx-border px-3 pb-3 pt-2.5">
                          <input
                            type="text"
                            value={customTitle}
                            onChange={(e) => setCustomTitle(e.target.value)}
                            placeholder={`제목 (기본: ${plan.title})`}
                            className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-[12px] focus:border-[var(--lx-accent-border)]"
                          />
                          <input
                            type="text"
                            value={customSubtitle}
                            onChange={(e) => setCustomSubtitle(e.target.value)}
                            placeholder="부제 · 성경 장절 · 출처 (선택)"
                            className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-[12px] focus:border-[var(--lx-accent-border)]"
                          />
                          <textarea
                            rows={2}
                            value={customBody}
                            onChange={(e) => setCustomBody(e.target.value)}
                            placeholder="본문 인용구 또는 실천 항목(줄바꿈 구분, 선택)"
                            className="lx-focus-ring w-full resize-none rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-[12px] focus:border-[var(--lx-accent-border)]"
                          />
                          <input
                            type="text"
                            value={customPrompt}
                            onChange={(e) => setCustomPrompt(e.target.value)}
                            placeholder="배경 그림 분위기/장면 묘사 (AI 키 연결 시 적용)"
                            className="lx-focus-ring w-full rounded-lg border border-lx-border bg-lx-elevated px-3 py-1.5 text-[11.5px] focus:border-[var(--lx-accent-border)]"
                          />
                        </div>
                      )}
                    </div>
                  );
                })()}

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={!canEdit || busyGen}
                    onClick={() => void handleGenerate()}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-lx-ink px-4 py-2.5 text-[12.5px] font-semibold text-lx-elevated transition hover:opacity-90 disabled:opacity-50"
                  >
                    {busyGen ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                    <span>{busyGen ? '고해상도 생성 중…' : '이미지 만들기'}</span>
                  </button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    onChange={(e) => void handleUploadFile(e)}
                    className="hidden"
                  />
                  <button
                    type="button"
                    disabled={!canEdit || busyUpload}
                    onClick={() => fileInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-lx-border bg-lx-surface px-3.5 py-2.5 text-[12px] font-semibold text-lx-ink-2 hover:bg-lx-hover disabled:opacity-50"
                  >
                    {busyUpload ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                    <span>직접 업로드</span>
                  </button>
                  <button
                    type="button"
                    disabled={!canEdit || busyBatch || busyGen}
                    onClick={() => void handleBatchGenerate()}
                    className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-[var(--lx-accent-border)] bg-lx-accent-soft px-3.5 py-2 text-[12px] font-semibold text-lx-accent transition hover:opacity-90 disabled:opacity-50"
                  >
                    {busyBatch ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Layers className="h-3.5 w-3.5" />}
                    <span>{busyBatch ? '핵심 블록 일괄 생성 중…' : '핵심 블록 일괄 생성 (최대 5장)'}</span>
                  </button>
                </div>
              </div>

              {/* Right: Gallery */}
              <div className="lg:col-span-7">
                <div className="mb-2 flex items-center justify-between">
                  <div className="text-[12px] font-semibold text-lx-ink-2">
                    내 강의 비주얼 갤러리 <span className="font-mono text-lx-muted">({assets.length})</span>
                  </div>
                </div>
                {assets.length === 0 ? (
                  <div className="flex h-64 flex-col items-center justify-center rounded-2xl border border-dashed border-lx-border bg-lx-surface text-center px-6">
                    <ImageIcon className="h-8 w-8 text-lx-muted/60" />
                    <p className="mt-2.5 text-[13px] font-medium text-lx-ink-2">아직 생성된 이미지가 없습니다</p>
                    <p className="mt-1 text-[11.5px] text-lx-muted">
                      왼쪽에서 비율·스타일을 고르고 <strong>이미지 만들기</strong>를 누르면 강의안·PPT·DOCX에 바로 삽입할 수 있습니다.
                    </p>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2">
                    {assets.map((ast) => (
                      <div
                        key={ast.id}
                        className="group overflow-hidden rounded-xl border border-lx-border bg-lx-surface shadow-[var(--lx-shadow-xs)] transition hover:border-[var(--lx-accent-border)]"
                      >
                        <button
                          type="button"
                          onClick={() => {
                            setLightboxZoom('fit');
                            setLightboxAsset(ast);
                          }}
                          title="클릭하여 크게 보기"
                          className="lx-focus-ring relative block w-full overflow-hidden bg-lx-rail text-left"
                          style={{ ...getAssetAspectStyle(ast), maxHeight: '340px' }}
                        >
                          <img
                            src={ast.url}
                            alt={ast.title}
                            loading="lazy"
                            className="h-full w-full object-contain transition duration-200 group-hover:scale-[1.015]"
                          />
                          <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/0 opacity-0 transition group-hover:bg-black/28 group-hover:opacity-100">
                            <span className="inline-flex items-center gap-1.5 rounded-full bg-black/75 px-3 py-1.5 text-[12px] font-semibold text-white shadow-lg">
                              <Maximize2 className="h-3.5 w-3.5" />
                              크게 보기
                            </span>
                          </div>
                        </button>
                        <div className="p-2.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate text-[12px] font-semibold text-lx-ink">{ast.title}</span>
                            <span className="shrink-0 rounded bg-lx-rail px-1.5 py-0.5 font-mono text-[11.5px] text-lx-muted">
                              {ast.ratio}
                            </span>
                          </div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[11.5px] text-lx-muted">
                            <span>{ast.preset_label} · {ast.style_label}</span>
                            {ast.mood_label && (
                              <span className="rounded bg-lx-rail px-1.5 py-0.2 text-[11.5px] text-lx-ink-2">
                                {ast.mood_label}
                              </span>
                            )}
                          </div>
                          <div className="mt-2 flex items-center gap-1.5">
                            {canEdit && (
                              <button
                                type="button"
                                onClick={() => onInsertAssetToBlock(ast, focusedBlockId)}
                                className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg bg-lx-accent-soft px-2 py-1 text-[11.5px] font-semibold text-lx-accent hover:opacity-85"
                              >
                                <Plus className="h-3 w-3" /> 블록에 삽입
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => handleDownloadAsset(ast)}
                              className="rounded-lg border border-lx-border bg-lx-elevated p-1.5 text-lx-ink-2 hover:bg-lx-hover"
                              title="PNG 다운로드"
                            >
                              <Download className="h-3.5 w-3.5" />
                            </button>
                            {canEdit && (
                              <button
                                type="button"
                                onClick={() => setDeleteTarget(ast)}
                                className="rounded-lg border border-lx-border bg-lx-elevated p-1.5 text-lx-muted hover:text-red-600"
                                title="삭제"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {tab === 'infographic' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {(presets.infographic_templates || []).map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setIgTemplate(t.id)}
                      className={`rounded-lg border px-2.5 py-1 text-[11.5px] font-medium transition ${
                        igTemplate === t.id
                          ? 'border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-accent'
                          : 'border-lx-border bg-lx-surface text-lx-ink-2 hover:bg-lx-hover'
                      }`}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {(presets.infographic_palettes || []).map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setIgPalette(p.id)}
                      title={p.label}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11.5px] font-medium ${
                        igPalette === p.id
                          ? 'border-[var(--lx-accent-border)] bg-lx-accent-soft text-lx-ink'
                          : 'border-lx-border bg-lx-surface text-lx-ink-2'
                      }`}
                    >
                      {igPalette === p.id && <Check className="h-3 w-3 text-lx-accent" />}
                      <span
                        className="h-3 w-3 rounded-full border border-black/15"
                        style={{ backgroundColor: p.primary || '#1E3A5F' }}
                      />
                      <span>{p.label}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2">
                {canEdit && (
                  <button
                    type="button"
                    disabled={igIllustBusy}
                    onClick={async () => {
                      setIgIllustBusy(true);
                      try {
                        const res = await api.lectureGenerateIllustration(plan.id);
                        onToast(res.message || (res.ok ? '삽화를 생성했습니다.' : 'AI 키가 없어 기본 그래픽을 유지합니다.'));
                        if (res.ok) {
                          await loadData();
                          await loadInfographicPreview();
                        }
                      } catch {
                        onToast('삽화 생성에 실패했습니다.');
                      } finally {
                        setIgIllustBusy(false);
                      }
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[11.5px] font-semibold text-lx-ink-2 hover:bg-lx-hover disabled:opacity-50"
                  >
                    {igIllustBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                    <span>AI 삽화 추가</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() =>
                    void api.lectureDownloadExport(plan.id, { format: 'png', template: igTemplate, palette: igPalette })
                  }
                  className="inline-flex items-center gap-1 rounded-lg bg-lx-ink px-3 py-1.5 text-[11.5px] font-semibold text-lx-elevated hover:opacity-90"
                >
                  <Download className="h-3.5 w-3.5" /> 2× PNG 저장
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void api.lectureDownloadExport(plan.id, {
                      format: 'infographic_pdf',
                      template: igTemplate,
                      palette: igPalette,
                    })
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-lx-border bg-lx-surface px-3 py-1.5 text-[11.5px] font-semibold text-lx-ink-2 hover:bg-lx-hover"
                >
                  <Download className="h-3.5 w-3.5" /> A4 PDF 저장
                </button>
              </div>

              <div className="relative h-[520px] w-full overflow-hidden rounded-xl border border-lx-border bg-white">
                {igLoading && (
                  <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/90 p-8">
                    <div className="w-64">
                      <LxSkeleton lines={5} />
                    </div>
                  </div>
                )}
                <iframe
                  title="인포그래픽 미리보기"
                  sandbox="allow-same-origin"
                  srcDoc={igHtml}
                  className="h-full w-full border-0"
                />
              </div>
            </div>
          )}

          {tab === 'addon' && (
            <div className="space-y-4">
              <p className="text-[12.5px] text-lx-muted">
                현재 강의안의 원문과 블록을 바탕으로, 바로 강단과 소그룹에서 쓸 수 있는 확장 블록을 1클릭으로 덧붙입니다.
              </p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {presets.creative_addons.map((ad) => (
                  <div
                    key={ad.id}
                    className="flex flex-col justify-between rounded-xl border border-lx-border bg-lx-surface p-4"
                  >
                    <div>
                      <h3 className="text-[14px] font-bold text-lx-ink">{ad.label}</h3>
                      <p className="mt-1 text-[12px] leading-relaxed text-lx-muted">{ad.desc}</p>
                    </div>
                    <button
                      type="button"
                      disabled={!canEdit || addonBusy !== null}
                      onClick={() => void handleGenerateAddon(ad.id, ad.label)}
                      className="mt-4 inline-flex items-center justify-center gap-1.5 rounded-lg bg-lx-ink px-3 py-2 text-[12px] font-semibold text-lx-elevated transition hover:opacity-90 disabled:opacity-50"
                    >
                      {addonBusy === ad.id ? (
                        <span className="h-2 w-2 rounded-full bg-current opacity-75" />
                      ) : (
                        <Plus className="h-3.5 w-3.5" />
                      )}
                      <span>{addonBusy === ad.id ? '생성 중…' : '강의안에 바로 추가'}</span>
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {lightboxAsset && (() => {
        const idx = assets.findIndex((a) => a.id === lightboxAsset.id);
        const hasPrev = idx > 0;
        const hasNext = idx >= 0 && idx < assets.length - 1;
        return (
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`${lightboxAsset.title} 확대 보기`}
            className="fixed inset-0 z-[95] flex flex-col bg-black/82 backdrop-blur-sm"
            onClick={(e) => {
              e.stopPropagation();
              setLightboxAsset(null);
            }}
          >
            {/* Top Bar */}
            <div
              className="flex flex-wrap items-center justify-between gap-3 border-b border-white/15 bg-black/55 px-5 py-3 text-white"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="truncate text-[14px] font-bold">{lightboxAsset.title}</span>
                  <span className="rounded bg-white/15 px-2 py-0.5 font-mono text-[11.5px]">
                    {lightboxAsset.ratio} · {lightboxAsset.width}×{lightboxAsset.height}
                  </span>
                  {lightboxAsset.mood_label && (
                    <span className="rounded bg-amber-300/20 px-2 py-0.5 text-[11.5px] text-amber-200">
                      {lightboxAsset.mood_label}
                    </span>
                  )}
                </div>
                <div className="mt-0.5 text-[12px] text-white/70">
                  {lightboxAsset.preset_label} · {lightboxAsset.style_label}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex overflow-hidden rounded-lg border border-white/20 bg-white/10">
                  {(['fit', '100', '150'] as const).map((z) => (
                    <button
                      key={z}
                      type="button"
                      onClick={() => setLightboxZoom(z)}
                      className={`lx-focus-ring px-2.5 py-1 text-[12px] font-semibold transition ${
                        lightboxZoom === z ? 'bg-white text-black' : 'text-white/85 hover:bg-white/15'
                      }`}
                    >
                      {z === 'fit' ? '맞춤' : `${z}%`}
                    </button>
                  ))}
                </div>
                {canEdit && (
                  <button
                    type="button"
                    onClick={() => {
                      onInsertAssetToBlock(lightboxAsset, focusedBlockId);
                      setLightboxAsset(null);
                    }}
                    className="lx-focus-ring inline-flex items-center gap-1 rounded-lg bg-white px-3 py-1.5 text-[12px] font-semibold text-black hover:bg-white/90"
                  >
                    <Plus className="h-3.5 w-3.5" /> 블록에 삽입
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => handleDownloadAsset(lightboxAsset)}
                  className="lx-focus-ring inline-flex items-center gap-1 rounded-lg border border-white/25 bg-white/10 px-3 py-1.5 text-[12px] font-semibold text-white hover:bg-white/20"
                >
                  <Download className="h-3.5 w-3.5" /> PNG 다운로드
                </button>
                <button
                  type="button"
                  onClick={() => setLightboxAsset(null)}
                  aria-label="확대 창 닫기"
                  className="lx-focus-ring rounded-lg border border-white/25 bg-white/10 p-1.5 text-white hover:bg-white/20"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            {/* Canvas */}
            <div className="relative flex min-h-0 flex-1 items-center justify-center overflow-auto p-6">
              {hasPrev && (
                <button
                  type="button"
                  aria-label="이전 이미지"
                  onClick={(e) => {
                    e.stopPropagation();
                    setLightboxZoom('fit');
                    setLightboxAsset(assets[idx - 1]);
                  }}
                  className="lx-focus-ring fixed left-4 top-1/2 z-10 -translate-y-1/2 rounded-full bg-black/60 p-2.5 text-white hover:bg-black/85"
                >
                  <ChevronLeft className="h-5 w-5" />
                </button>
              )}
              <img
                src={lightboxAsset.url}
                alt={lightboxAsset.title}
                onClick={(e) => {
                  e.stopPropagation();
                  setLightboxZoom((cur) => (cur === 'fit' ? '100' : 'fit'));
                }}
                style={
                  lightboxZoom === 'fit'
                    ? { maxHeight: '80vh', maxWidth: '90vw' }
                    : lightboxZoom === '100'
                      ? { width: `${lightboxAsset.width}px`, maxWidth: 'none' }
                      : { width: `${Math.round(lightboxAsset.width * 1.5)}px`, maxWidth: 'none' }
                }
                className="cursor-zoom-in rounded-md bg-transparent object-contain shadow-2xl"
              />
              {hasNext && (
                <button
                  type="button"
                  aria-label="다음 이미지"
                  onClick={(e) => {
                    e.stopPropagation();
                    setLightboxZoom('fit');
                    setLightboxAsset(assets[idx + 1]);
                  }}
                  className="lx-focus-ring fixed right-4 top-1/2 z-10 -translate-y-1/2 rounded-full bg-black/60 p-2.5 text-white hover:bg-black/85"
                >
                  <ChevronRight className="h-5 w-5" />
                </button>
              )}
            </div>
          </div>
        );
      })()}

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="이미지 자산 삭제"
        description={`'${deleteTarget?.title || ''}' 이미지를 삭제할까요? 블록에 삽입된 연결도 함께 해제됩니다.`}
        confirmLabel="삭제"
        tone="danger"
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
};
