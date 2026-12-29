import { Rail } from "../../components/shell";
import { HOME, entriesFor, footer } from "../../components/company/navigation";
import { useAccess } from "./hiring/shared";

/** Shows only what this person's role may open. The server checks every request again. */
export default function Sidebar({ onOpen }: { onOpen?: () => void }) {
  return <Rail label="Company" home={HOME} groups={entriesFor(useAccess())} footer={footer} onOpen={onOpen} />;
}
