import { BrowserRouter,Routes,Route,Navigate } from "react-router-dom"

import Auth from "./pages/Auth"
import Dashboard from "./pages/Dashboard"
import UploadNotes from "./pages/UploadNotes"
import Actions from "./pages/Actions"
import ProtectedRoute from "./routes/ProtectedRoute"
import AppShell from "./Layout/AppShell"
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

        <Route element={<ProtectedRoute><AppShell/></ProtectedRoute>}>

          <Route path="/dashboard" element={<Dashboard/>} />
          <Route path="/upload" element={<UploadNotes/>} />
          <Route path="/actions" element={<Actions/>} />
          <Route path="/meetings" element={<Meetings/>} />
          <Route path="/meetings/:id" element={<MeetingDetail/>} />
          <Route path="/ask" element={<AskAI/>} />
          <Route path="/insights" element={<Insights/>} />
          <Route path="/calendar" element={<Calendar/>} />
          <Route path="/schedule" element={<ScheduleMeeting/>} />
          <Route path="/my-tasks" element={<MyTasks/>} />
          <Route path="/activity" element={<Activity/>} />
          <Route path="/team" element={<Team/>} />
          <Route path="/profile" element={<Profile/>} />

        </Route>

        <Route path="*" element={<Navigate to="/dashboard" replace/>} />

      </Routes>

    </BrowserRouter>

  )

}