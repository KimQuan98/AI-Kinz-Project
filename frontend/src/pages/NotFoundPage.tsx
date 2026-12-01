import { Compass } from 'lucide-react'
import { Link } from 'react-router-dom'
import { EmptyState } from '../components/states'

export default function NotFoundPage() {
  return (
    <div className="page">
      <EmptyState icon={<Compass size={22} />} title="Page not found"
        action={<Link className="btn primary" to="/">Go to Home</Link>}>
        This Studio page does not exist.
      </EmptyState>
    </div>
  )
}
