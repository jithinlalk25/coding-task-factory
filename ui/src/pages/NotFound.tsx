import { Link } from "react-router-dom";
import { Empty } from "../components/States";
import { useTitle } from "../lib/useApi";

export function NotFoundPage() {
  useTitle("Not found");
  return (
    <Empty title="Page not found" action={<Link className="btn" to="/">Go to the overview</Link>}>
      <p>This address doesn't match any page.</p>
    </Empty>
  );
}
