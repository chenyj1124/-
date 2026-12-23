import type { ModelInfo } from "../types";
import { request } from "./client";

export async function listModels(): Promise<ModelInfo[]> {
  return request<ModelInfo[]>("/models");
}
