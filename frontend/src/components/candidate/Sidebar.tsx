import { Rail } from "../shell";
import { groups, settings } from "./navigation";

export default function Sidebar({ onOpen }: { onOpen?: () => void }) {
  return <Rail label="Main" home="/dashboard" groups={groups} footer={[settings]} onOpen={onOpen} />;
}
