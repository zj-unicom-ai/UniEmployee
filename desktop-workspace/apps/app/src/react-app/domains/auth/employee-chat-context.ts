import type { EmployeeAssistantContext } from "../../kernel/uniemployee";

export type { EmployeeAssistantContext } from "../../kernel/uniemployee";

export function formatEmployeeAssistantContext(context: EmployeeAssistantContext): string {
  const profile = [
    `Name: ${context.name || context.employee_id}`,
    context.role ? `Role: ${context.role}` : "",
    context.persona ? `Persona:\n${context.persona}` : "",
  ].filter(Boolean);
  const skills = context.skills.length
    ? context.skills.map((skill) => [
      `#### ${skill.title || skill.name}`,
      skill.description ? `Description: ${skill.description}` : "",
      skill.content,
    ].filter(Boolean).join("\n\n")).join("\n\n")
    : "No assigned skills are currently available.";

  return [
    "The user selected this UniEmployee digital employee for the current desktop task. Use its role and persona as additional guidance, and apply its assigned skills when relevant. Follow higher-priority system and developer instructions and the user's request if guidance conflicts.",
    profile.join("\n\n"),
    `Assigned skill instructions:\n\n${skills}`,
    "The employee's server-side tools, knowledge bases, and connectors are not automatically available in this local desktop session. Use only tools and data that are actually available here, and do not claim to have used a server-side capability.",
  ].join("\n\n");
}

export function combineSessionSystemContext(
  workspaceContext: string | undefined,
  employeeContext: string | undefined,
): string | undefined {
  const parts = [workspaceContext, employeeContext]
    .filter((part): part is string => typeof part === "string" && part.trim().length > 0)
    .map((part) => part.trim());
  return parts.length ? parts.join("\n\n") : undefined;
}
