import { ChevronDownIcon } from "../../components/BrandMark";
import type { ModelInfo } from "../../types";

interface ModelSelectorProps {
  models: ModelInfo[];
  selectedId: string;
  onSelect: (id: string) => void;
}

export default function ModelSelector({
  models,
  selectedId,
  onSelect,
}: ModelSelectorProps) {
  return (
    <div className="model-selector-wrap">
      <select
        className="model-selector"
        value={selectedId}
        onChange={(e) => onSelect(e.target.value)}
        aria-label="选择模型"
      >
        {models.map((model) => (
          <option
            key={model.id}
            value={model.id}
            disabled={!model.available}
          >
            {model.display_name}
            {!model.available ? "（未配置）" : ""}
          </option>
        ))}
      </select>
      <ChevronDownIcon className="model-selector-chevron" />
    </div>
  );
}
