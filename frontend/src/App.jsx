import { BrowserRouter,Routes,Route,Navigate } from "react-router-dom"

import Auth from "./pages/Auth"
import Dashboard from "./pages/Dashboard"
import UploadNotes from "./pages/UploadNotes"
import Actions from "./pages/Actions"
import ProtectedRoute from "./routes/ProtectedRoute"
import Meetings from "./pages/Meetings"
import MeetingDetail from "./pages/MeetingDetail"
import Profile from "./pages/Profile"
import Team from "./pages/Team"
import MyTasks from "./pages/MyTasks"
import Activity from "./pages/Activity"
import Calendar from "./pages/Calendar"
import ScheduleMeeting from "./pages/ScheduleMeeting"
import AskAI from "./pages/AskAI"
import Insights from "./pages/Insights"
import ForgotPassword from "./pages/ForgotPassword"
import ResetPassword from "./pages/ResetPassword"
import VerifyEmail from "./pages/VerifyEmail"

export default function App(){

  return(

    <BrowserRouter>

      <Routes>

        <Route path="/" element={<Auth/>}/>

        <Route path="/register" element={<Auth/>}/>

        <Route path="/forgot" element={<ForgotPassword/>}/>

        <Route path="/reset" element={<ResetPassword/>}/>

        <Route path="/verify" element={<VerifyEmail/>}/>

        <Route
        path="/dashboard"
        element={
        <ProtectedRoute>
        <Dashboard/>
        </ProtectedRoute>
        }
        />

        <Route
        path="/upload"
        element={
        <ProtectedRoute>
        <UploadNotes/>
        </ProtectedRoute>
        }
        />

        <Route
        path="/actions"
        element={
        <ProtectedRoute>
        <Actions/>
        </ProtectedRoute>
        }
        />

        <Route
 path="/meetings"
 element={
 <ProtectedRoute>
 <Meetings/>
 </ProtectedRoute>
 }
/>

        <Route path="/meetings/:id" element={<ProtectedRoute><MeetingDetail/></ProtectedRoute>} />

        <Route path="/ask" element={<ProtectedRoute><AskAI/></ProtectedRoute>} />

        <Route path="/insights" element={<ProtectedRoute><Insights/></ProtectedRoute>} />

        <Route path="/calendar" element={<ProtectedRoute><Calendar/></ProtectedRoute>} />

        <Route path="/schedule" element={<ProtectedRoute><ScheduleMeeting/></ProtectedRoute>} />

        <Route path="/my-tasks" element={<ProtectedRoute><MyTasks/></ProtectedRoute>} />

        <Route path="/activity" element={<ProtectedRoute><Activity/></ProtectedRoute>} />

        <Route path="/team" element={<ProtectedRoute><Team/></ProtectedRoute>} />

        <Route path="/profile" element={<ProtectedRoute><Profile/></ProtectedRoute>} />

        <Route path="*" element={<Navigate to="/dashboard" replace/>} />

      </Routes>

    </BrowserRouter>

  )

}