/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it, vi } from "vitest";
import type { IIssueDetail } from "./root.store";
vi.mock("@/lib/store-context", () => ({ rootStore: {} }));

import { IssueRelationStore } from "./relation.store";

describe("IssueRelationStore.removeRelation", () => {
  it("removes only the removed work item from the reverse relation", async () => {
    const rootStore = { activity: { fetchActivities: vi.fn() } } as unknown as IIssueDetail;
    const store = new IssueRelationStore(rootStore);
    store.relationMap = {
      build: { blocked_by: ["design"], blocking: [], relates_to: [], duplicate: [] },
      design: { blocked_by: [], blocking: ["build", "ship"], relates_to: [], duplicate: [] },
    };

    await store.removeRelation("workspace", "project", "build", "blocked_by", "design", true);

    expect(store.relationMap.build.blocked_by).toEqual([]);
    expect(store.relationMap.design.blocking).toEqual(["ship"]);
  });
});
