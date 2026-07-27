import { useMemo, useState } from "react";
import { Alert as AntAlert, Button as AntButton, Drawer, Empty, Input as AntInput, Select, Space, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { AlertCircle, CheckCircle2, Copy, FileText, PencilLine } from "lucide-react";
import { savePrompts } from "../apis/api";
import type { AppState } from "../types/index";
import { dimColor, PROMPT_CN_FIELDS, promptLabel, promptTextOf, textValue } from "../utils/hotdata";

export function PromptsPage({ state, setState }: { state: AppState; setState: React.Dispatch<React.SetStateAction<AppState>> }) {
  const promptRun = state.latestPromptRun;
  const [error, setError] = useState<string | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [filterDim, setFilterDim] = useState<string>("all");
  const [keyword, setKeyword] = useState("");
  const [activePromptIndex, setActivePromptIndex] = useState<number | null>(null);

  const prompts = promptRun?.prompts ?? [];
  const dims = useMemo(() => {
    const set = new Set(prompts.map((p) => p.image_prompt_dimension_id || "general"));
    return ["all", ...Array.from(set)];
  }, [prompts]);

  const filteredEntries = useMemo(() => (
    prompts
      .map((prompt, index) => ({ prompt, index }))
      .filter(({ prompt }) => filterDim === "all" || (prompt.image_prompt_dimension_id || "general") === filterDim)
      .filter(({ prompt }) => {
        const text = [
          promptLabel(prompt, 0),
          prompt.source_title,
          prompt.post_id,
          promptTextOf(prompt),
          prompt.prompt_cn?.summary,
        ].filter(Boolean).join(" ").toLowerCase();
        return !keyword.trim() || text.includes(keyword.trim().toLowerCase());
      })
  ), [prompts, filterDim, keyword]);

  const activePrompt = activePromptIndex === null ? null : prompts[activePromptIndex] ?? null;

  async function onSave() {
    if (!promptRun) return;
    try {
      const result = await savePrompts({ prompt_job_id: promptRun.jobId, prompts: promptRun.prompts });
      setState((prev) => prev.latestPromptRun ? ({
        ...prev,
        latestPromptRun: {
          ...prev.latestPromptRun,
          outputPath: result.output_path,
          prompts: result.prompts,
        },
      }) : prev);
    } catch (e: any) {
      setError(e.message ?? "保存失败");
    }
  }

  function updatePromptField(index: number, field: string, value: string) {
    setState((prev) => {
      if (!prev.latestPromptRun) return prev;
      const updated = [...prev.latestPromptRun.prompts];
      updated[index] = { ...updated[index], [field]: value };
      return { ...prev, latestPromptRun: { ...prev.latestPromptRun, prompts: updated } };
    });
  }

  function updatePromptCnField(index: number, field: string, value: string) {
    setState((prev) => {
      if (!prev.latestPromptRun) return prev;
      const updated = [...prev.latestPromptRun.prompts];
      const existing = updated[index].prompt_cn ?? {};
      updated[index] = { ...updated[index], prompt_cn: { ...existing, [field]: value } };
      return { ...prev, latestPromptRun: { ...prev.latestPromptRun, prompts: updated } };
    });
  }

  function copyPrompt(text: string, idx: number) {
    navigator.clipboard.writeText(text).then(() => {
      setCopiedIdx(idx);
      setTimeout(() => setCopiedIdx(null), 2000);
    });
  }

  const columns: ColumnsType<{ prompt: Record<string, any>; index: number }> = [
    {
      title: "标题",
      render: (_, { prompt, index }) => (
        <div>
          <div className="bold clamp2">{textValue(promptLabel(prompt, index))}</div>
          <div className="muted small clamp2">{textValue(prompt.prompt_cn?.summary || prompt.source_title || prompt.post_id)}</div>
        </div>
      ),
    },
    {
      title: "维度",
      width: 110,
      render: (_, { prompt }) => {
        const dim = prompt.image_prompt_dimension_id || "general";
        const dc = dimColor(dim);
        return <Tag style={{ background: dc.bg, color: dc.color, border: "none" }}>{dim}</Tag>;
      },
    },
    {
      title: "Prompt",
      render: (_, { prompt }) => <div className="muted small clamp2">{promptTextOf(prompt)}</div>,
    },
    {
      title: "状态",
      width: 110,
      render: (_, { prompt }) => {
        const edited = Boolean(String(prompt.prompt_cn?.editable_prompt || prompt.general_image_prompt_cn || "").trim());
        return <Tag color={edited ? "green" : "default"}>{edited ? "已补充" : "待补充"}</Tag>;
      },
    },
    {
      title: "操作",
      width: 120,
      render: (_, { index }) => (
        <AntButton type="link" onClick={() => setActivePromptIndex(index)}>
          编辑
        </AntButton>
      ),
    },
  ];

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Prompt编辑</h1>
          <p>列表浏览 Prompt，按条进入抽屉编辑，更适合批量筛选和精修</p>
        </div>
        {prompts.length > 0 && (
          <div className="page-header-actions">
            <button onClick={onSave}><CheckCircle2 size={15} />保存修改</button>
          </div>
        )}
      </header>

      {error && (
        <div className="alert error">
          <AlertCircle size={16} className="alert-icon" />
          <div className="alert-body"><div className="alert-title">操作失败</div><div>{error}</div></div>
        </div>
      )}

      {prompts.length > 0 && (
        <section className="card">
          <div className="row-between" style={{ marginBottom: 14 }}>
            <div className="card-title" style={{ marginBottom: 0 }}>
              <div className="card-title-icon" style={{ background: "#ede9fe", color: "#5b21b6" }}>
                <FileText size={15} />
              </div>
              Prompt 列表 · {prompts.length} 条
            </div>
            <Space wrap>
              <AntInput.Search
                placeholder="搜索标题、摘要或 Prompt"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                style={{ width: 280 }}
                allowClear
              />
              <Select
                value={filterDim}
                onChange={setFilterDim}
                options={dims.map((dim) => ({ value: dim, label: dim === "all" ? "全部维度" : dim }))}
                style={{ width: 160 }}
              />
            </Space>
          </div>
          <Table
            rowKey={({ index }) => index}
            columns={columns}
            dataSource={filteredEntries}
            pagination={{ pageSize: 8, showSizeChanger: false }}
            locale={{ emptyText: <Empty description="暂无 Prompt，请先生成" /> }}
            onRow={({ index }) => ({
              onClick: () => setActivePromptIndex(index),
            })}
          />
        </section>
      )}

      <Drawer
        title={activePrompt && activePromptIndex !== null ? textValue(promptLabel(activePrompt, activePromptIndex)) : "Prompt 编辑"}
        width={720}
        open={!!activePrompt}
        onClose={() => setActivePromptIndex(null)}
      >
        {activePrompt && activePromptIndex !== null && (
          <div className="drawer-stack">
            <Space wrap>
              <Tag>{activePrompt.image_prompt_dimension_id || "general"}</Tag>
              <Tag color="blue">{textValue(activePrompt.post_id, "未知 post_id")}</Tag>
            </Space>

            <AntAlert
              type="info"
              showIcon
              message={textValue(activePrompt.source_title, "来源标题缺失")}
            />

            <div className="compare-panel">
              <div className="row-between" style={{ marginBottom: 8 }}>
                <div className="compare-label">原始 Prompt（可编辑，用于生图）</div>
                <AntButton type="link" onClick={() => copyPrompt(promptTextOf(activePrompt), activePromptIndex)}>
                  {copiedIdx === activePromptIndex ? <CheckCircle2 size={14} /> : <Copy size={14} />}
                  {copiedIdx === activePromptIndex ? "已复制" : "复制"}
                </AntButton>
              </div>
              <textarea
                className="prompt-editor"
                value={promptTextOf(activePrompt)}
                rows={12}
                onChange={(e) => updatePromptField(activePromptIndex, "general_image_prompt", e.target.value)}
              />
            </div>

            <div className="compare-panel compare-panel-cn">
              <div className="compare-label">中文信息（可编辑）</div>
              <dl className="compact-dl">
                {PROMPT_CN_FIELDS.map(([field, label]) => (
                  <div key={field} className="dl-row">
                    <dt>{label}</dt>
                    <dd>
                      <textarea
                        className="inline-editor"
                        value={textValue(activePrompt.prompt_cn?.[field], "")}
                        rows={field === "summary" ? 2 : 3}
                        onChange={(e) => updatePromptCnField(activePromptIndex, field, e.target.value)}
                      />
                    </dd>
                  </div>
                ))}
              </dl>
            </div>

            <label className="editor-label">
              主 Prompt 说明
              <textarea
                className="prompt-editor"
                value={textValue(activePrompt.general_image_prompt_cn || activePrompt.prompt_cn?.editable_prompt, "")}
                rows={8}
                onChange={(e) => updatePromptCnField(activePromptIndex, "editable_prompt", e.target.value)}
              />
            </label>

            <Space>
              <AntButton type="primary" icon={<CheckCircle2 size={14} />} onClick={onSave}>
                保存修改
              </AntButton>
              <AntButton icon={<PencilLine size={14} />} onClick={() => setActivePromptIndex(null)}>
                返回列表
              </AntButton>
            </Space>
          </div>
        )}
      </Drawer>
    </div>
  );
}
