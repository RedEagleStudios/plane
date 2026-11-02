/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { ChevronRight } from "lucide-react";
// plane imports
import type { IGanttBlock } from "@plane/types";
import { Row } from "@plane/ui";
import { cn } from "@plane/utils";
// components
import { MultipleSelectEntityAction } from "@/components/core/multiple-select";
import { IssueGanttSidebarBlock } from "@/components/issues/issue-layouts/gantt/blocks";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import type { TSelectionHelper } from "@/hooks/use-multiple-select";
import { useTimeLineChartStore } from "@/hooks/use-timeline-chart";
// local imports
import { BLOCK_HEIGHT, GANTT_SELECT_GROUP, SIDEBAR_INDENT_WIDTH } from "../../constants";

type Props = {
  block: IGanttBlock;
  depth: number;
  enableSelection: boolean;
  enableExpansion: boolean;
  isDragging: boolean;
  selectionHelpers?: TSelectionHelper;
  isEpic?: boolean;
};

export const IssuesSidebarBlock = observer(function IssuesSidebarBlock(props: Props) {
  const { block, depth, enableSelection, enableExpansion, isDragging, selectionHelpers, isEpic = false } = props;
  // router
  const { workspaceSlug } = useParams();
  // store hooks
  const {
    updateActiveBlockId,
    isBlockActive,
    getNumberOfDaysFromPosition,
    isBlockExpanded,
    toggleBlockExpanded,
    getBlockChildIds,
  } = useTimeLineChartStore();
  const {
    getIsIssuePeeked,
    issue: { getIssueById },
    subIssues: { fetchSubIssues, subscribeToSubIssues },
  } = useIssueDetail();

  const issue = getIssueById(block?.id);
  const projectId = issue?.project_id;
  const canExpand = enableExpansion && (issue?.sub_issues_count ?? 0) > 0;
  const isExpanded = canExpand && isBlockExpanded(block.id);
  const areChildrenLoaded = getBlockChildIds(block?.id) !== undefined;

  // load children once, and keep them fresh while the row stays expanded
  useEffect(() => {
    if (!isExpanded || !workspaceSlug || !projectId) return;
    if (!areChildrenLoaded)
      fetchSubIssues(workspaceSlug.toString(), projectId, block.id).catch((error) => {
        console.error("Error fetching sub-work items for the timeline:", error);
      });
    return subscribeToSubIssues(workspaceSlug.toString(), projectId, block.id);
  }, [areChildrenLoaded, block.id, fetchSubIssues, isExpanded, projectId, subscribeToSubIssues, workspaceSlug]);

  const isBlockComplete = !!block?.start_date && !!block?.target_date;
  const duration = isBlockComplete ? getNumberOfDaysFromPosition(block?.position?.width) : undefined;

  if (!block?.data) return null;

  const isIssueSelected = selectionHelpers?.getIsEntitySelected(block.id);
  const isIssueFocused = selectionHelpers?.getIsEntityActive(block.id);
  const isBlockHoveredOn = isBlockActive(block.id);

  return (
    <div
      className={cn("group/list-block", {
        "rounded-sm bg-layer-1": isDragging,
        "rounded-l-sm border border-r-0 border-accent-strong": getIsIssuePeeked(block.data.id),
        "border border-r-0 border-strong-1": isIssueFocused,
      })}
      onMouseEnter={() => updateActiveBlockId(block.id)}
      onMouseLeave={() => updateActiveBlockId(null)}
    >
      <Row
        className={cn(
          "group flex w-full items-center gap-2 bg-layer-transparent pr-4 hover:bg-layer-transparent-hover",
          {
            "bg-layer-transparent-hover": isBlockHoveredOn,
            "bg-accent-primary/5 hover:bg-accent-primary/10": isIssueSelected,
            "bg-accent-primary/10": isIssueSelected && isBlockHoveredOn,
          }
        )}
        style={{
          height: `${BLOCK_HEIGHT}px`,
        }}
      >
        {enableSelection && selectionHelpers && (
          <div className="absolute left-1 flex items-center gap-2">
            <MultipleSelectEntityAction
              className={cn(
                "pointer-events-none opacity-0 transition-opacity group-hover/list-block:pointer-events-auto group-hover/list-block:opacity-100",
                {
                  "pointer-events-auto opacity-100": isIssueSelected,
                }
              )}
              groupId={GANTT_SELECT_GROUP}
              id={block.id}
              selectionHelpers={selectionHelpers}
            />
          </div>
        )}
        <div
          className="flex h-full flex-grow items-center justify-between gap-2 truncate"
          style={{ paddingLeft: `${depth * SIDEBAR_INDENT_WIDTH}px` }}
        >
          {enableExpansion && (
            <div className="grid size-4 flex-shrink-0 place-items-center">
              {canExpand && (
                <button
                  type="button"
                  aria-expanded={isExpanded}
                  className="grid size-4 place-items-center rounded-xs text-placeholder hover:bg-layer-1-hover hover:text-primary"
                  onClick={(e) => {
                    e.stopPropagation();
                    toggleBlockExpanded(block.id);
                  }}
                >
                  <ChevronRight className={cn("size-3.5 transition-transform", { "rotate-90": isExpanded })} />
                </button>
              )}
            </div>
          )}
          <div className="flex-grow truncate">
            <IssueGanttSidebarBlock issueId={block.data.id} isEpic={isEpic} />
          </div>
          {duration && (
            <div className="flex-shrink-0 text-13 text-secondary">
              <span>
                {duration} day{duration > 1 ? "s" : ""}
              </span>
            </div>
          )}
        </div>
      </Row>
    </div>
  );
});
