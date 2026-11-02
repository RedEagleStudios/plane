/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// hooks
import { useTimeLineChartStore } from "@/hooks/use-timeline-chart";
// local imports
import { BLOCK_BAR_HEIGHT, BLOCK_HEIGHT } from "../constants";
import { getPositionFromDate } from "../views";

type Props = {
  width: number;
  showAllBlocks: boolean;
};

type TBarBox = { left: number; right: number; centerY: number; top: number; bottom: number };

/** horizontal run before a dependency line turns */
const DEPENDENCY_GAP = 12;
/** distance of the sub-work item trunk from the parent bar's left edge */
const TRUNK_OFFSET = 12;
const CORNER_RADIUS = 6;

/** vertical then horizontal run with a rounded corner */
const getElbowPath = (x: number, fromY: number, toX: number, toY: number) => {
  const radius = Math.min(CORNER_RADIUS, Math.abs(toX - x), Math.abs(toY - fromY));
  const xDirection = Math.sign(toX - x);
  const yDirection = Math.sign(toY - fromY);
  return `M ${x} ${fromY} V ${toY - yDirection * radius} Q ${x} ${toY} ${x + xDirection * radius} ${toY} H ${toX}`;
};

/** finish-to-start path that always enters the blocked bar from the left */
const getDependencyPath = (from: TBarBox, to: TBarBox) => {
  const startX = from.right;
  const endX = to.left - 1;
  if (endX - startX >= DEPENDENCY_GAP * 2) {
    const turnX = startX + DEPENDENCY_GAP;
    return `M ${startX} ${from.centerY} H ${turnX} V ${to.centerY} H ${endX}`;
  }
  // the blocked bar starts too early: route through the gap between the two rows
  const laneY =
    to.centerY > from.centerY
      ? to.top - (BLOCK_HEIGHT - BLOCK_BAR_HEIGHT) / 2
      : to.bottom + (BLOCK_HEIGHT - BLOCK_BAR_HEIGHT) / 2;
  return `M ${startX} ${from.centerY} h ${DEPENDENCY_GAP} V ${laneY} H ${endX - DEPENDENCY_GAP} V ${to.centerY} H ${endX}`;
};

export const GanttChartRelationLines = observer(function GanttChartRelationLines(props: Props) {
  const { width, showAllBlocks } = props;
  const { getVisibleRows, getBlockById, getDependencies, activeBlockId, showRelationLines, currentViewData } =
    useTimeLineChartStore();

  if (!currentViewData) return null;

  const rows = getVisibleRows(showAllBlocks);
  const height = rows.length * BLOCK_HEIGHT;
  const dayWidth = currentViewData.data.dayWidth;
  const todayX = getPositionFromDate(currentViewData, new Date(), 0) + dayWidth / 2;

  const barByRowKey = new Map<string, TBarBox>();
  // dependencies point at the first row a block appears in
  const barByBlockId = new Map<string, TBarBox>();
  rows.forEach((row, index) => {
    const position = getBlockById(row.id)?.position;
    if (!position) return;
    const top = index * BLOCK_HEIGHT + (BLOCK_HEIGHT - BLOCK_BAR_HEIGHT) / 2;
    const bar = {
      left: position.marginLeft,
      right: position.marginLeft + position.width,
      top,
      bottom: top + BLOCK_BAR_HEIGHT,
      centerY: top + BLOCK_BAR_HEIGHT / 2,
    };
    barByRowKey.set(row.key, bar);
    if (!barByBlockId.has(row.id)) barByBlockId.set(row.id, bar);
  });

  const hierarchyPaths = showRelationLines
    ? rows.flatMap((row) => {
        if (!row.parentId) return [];
        const parent = barByRowKey.get(row.key.slice(0, row.key.lastIndexOf("/")));
        const child = barByRowKey.get(row.key);
        if (!parent || !child) return [];

        const trunkX = parent.left + Math.min(TRUNK_OFFSET, (parent.right - parent.left) / 2);
        // the child overlaps the trunk, so the trunk ends on top of the child's bar
        const path =
          child.left > trunkX + CORNER_RADIUS
            ? getElbowPath(trunkX, parent.bottom, child.left, child.centerY)
            : child.right < trunkX - CORNER_RADIUS
              ? getElbowPath(trunkX, parent.bottom, child.right, child.centerY)
              : `M ${trunkX} ${parent.bottom} V ${child.top}`;
        return [{ key: row.key, path, isActive: activeBlockId === row.id || activeBlockId === row.parentId }];
      })
    : [];

  const dependencyPaths = showRelationLines
    ? getDependencies().flatMap(({ blockingId, blockedId }) => {
        const from = barByBlockId.get(blockingId);
        const to = barByBlockId.get(blockedId);
        if (!from || !to || blockingId === blockedId) return [];
        return [
          {
            key: `${blockingId}:${blockedId}`,
            path: getDependencyPath(from, to),
            arrowX: to.left - 1,
            arrowY: to.centerY,
            // the blocked work item is scheduled to start before its blocker ends
            isConflict: from.right > to.left,
            isActive: activeBlockId === blockingId || activeBlockId === blockedId,
          },
        ];
      })
    : [];

  return (
    <svg
      className="pointer-events-none absolute top-0 left-0 z-[4] overflow-visible"
      width={width}
      height={height}
      aria-hidden="true"
    >
      {todayX > 0 && todayX < width && (
        <line x1={todayX} x2={todayX} y1={0} y2={height} className="text-danger-primary" stroke="currentColor" />
      )}
      {hierarchyPaths.map(({ key, path, isActive }) => (
        <path
          key={key}
          d={path}
          fill="none"
          stroke="currentColor"
          strokeWidth={isActive ? 1.5 : 1}
          className={isActive ? "text-secondary" : "text-placeholder"}
        />
      ))}
      {dependencyPaths.map(({ key, path, arrowX, arrowY, isConflict, isActive }) => (
        <g
          key={key}
          className={isConflict ? "text-danger-primary" : isActive ? "text-accent-primary" : "text-tertiary"}
        >
          <path
            d={path}
            fill="none"
            stroke="currentColor"
            strokeWidth={isActive ? 2 : 1.25}
            strokeLinejoin="round"
            strokeDasharray={isConflict ? "4 3" : undefined}
          />
          <path
            d={`M ${arrowX - 6} ${arrowY - 4} L ${arrowX} ${arrowY} L ${arrowX - 6} ${arrowY + 4} Z`}
            fill="currentColor"
          />
        </g>
      ))}
    </svg>
  );
});
