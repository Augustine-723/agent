from uuid import uuid4

from markupsafe import escape
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from ..bridge import DuoRequestError, DuoUnavailable, agent_request
from ..sync import new_job, result_fields, approval_fields


class ProjectTask(models.Model):
    _inherit = "project.task"

    duo_goal = fields.Text(string="交辦需求", copy=False)
    duo_reply = fields.Text(string="決策答覆", copy=False)
    duo_stage = fields.Selection([
        ("pending","等待交辦"), ("active","Duo 執行中"), ("decision","等待決策"),
        ("answer_pending","答覆待同步"), ("blocked","需要處理"), ("done","已交付"),
        ("stopped","已停止"),
    ], string="Duo 狀態", readonly=True, copy=False, index=True)
    duo_job_id = fields.Char(string="Duo 任務 ID", readonly=True, copy=False)
    duo_question = fields.Text(string="Duo 待決策", readonly=True, copy=False)
    duo_result = fields.Text(string="Duo 結果", readonly=True, copy=False)
    duo_evidence = fields.Text(string="執行證據", readonly=True, copy=False)
    duo_revision = fields.Char(string="已通過的版本指紋", readonly=True, copy=False)
    duo_approved_revision = fields.Char(string="已核准的版本指紋", readonly=True, copy=False)
    duo_approval_receipt = fields.Char(readonly=True, copy=False)
    duo_approved_by = fields.Many2one("res.users", string="驗收核准人", readonly=True, copy=False)
    duo_checked_at = fields.Datetime(string="最後同步", readonly=True, copy=False, index=True)
    duo_request_key = fields.Char(readonly=True, copy=False)
    duo_topic_id = fields.Char(string="Duo 主題 ID", readonly=True, copy=False)
    duo_parent_job_id = fields.Char(readonly=True, copy=False)
    duo_source_job_id = fields.Char(readonly=True, copy=False, index=True)
    duo_sent_goal = fields.Text(readonly=True, copy=False)
    duo_question_id = fields.Integer(readonly=True, copy=False)
    duo_pending_reply = fields.Text(readonly=True, copy=False)
    duo_requester_id = fields.Many2one("res.users", readonly=True, copy=False)
    duo_activity_id = fields.Many2one("mail.activity", readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._duo_guard_fields(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._duo_guard_fields(vals)
        return super().write(vals)

    def _duo_guard_fields(self, vals):
        if any(key.startswith("duo_") and key not in ("duo_goal","duo_reply") for key in vals):
            raise AccessError(_("Duo 同步欄位由工作流程寫入。"))

    def _duo_write(self, vals):
        return super(ProjectTask, self).write(vals)

    def _duo_check_operator(self):
        self.ensure_one()
        self.check_access("write")
        if not self.env.user.has_group("duo_workbench.group_operator"):
            raise AccessError(_("需要 Duo 工作台操作員權限。"))

    def action_duo_dispatch(self):
        self._duo_check_operator()
        self.lock_for_update()
        if self.duo_stage and self.duo_stage not in ("done","stopped"):
            raise UserError(_("這筆工作仍在處理。"))
        goal = (self.duo_goal or "").strip()
        if not 0 < len(goal) <= 6000:
            raise UserError(_("請填寫目標，至多 6000 字。"))
        key = uuid4().hex
        topic = self.duo_topic_id or "odoo-"+(self.duo_request_key or key)
        self._duo_write({
            "duo_stage":"pending", "duo_request_key":key, "duo_sent_goal":goal,
            "duo_topic_id":topic, "duo_parent_job_id":self.duo_job_id or False,
            "duo_checked_at":False, "duo_result":False, "duo_evidence":False,
            "duo_job_id":False, "duo_question":False, "duo_question_id":0,
            "duo_revision":False, "duo_approved_revision":False, "duo_approved_by":False, "duo_approval_receipt":False,
            "duo_reply":False, "duo_pending_reply":False, "duo_requester_id":self.env.uid,
        })

    def action_duo_reply(self):
        self._duo_check_operator()
        self.lock_for_update()
        reply = (self.duo_reply or "").strip()
        if self.duo_stage!="decision" or not self.duo_question_id or not 0<len(reply)<=1600:
            raise UserError(_("請填寫目前問題的答覆，至多 1600 字。"))
        self._duo_write({"duo_stage":"answer_pending","duo_pending_reply":reply,"duo_reply":False})

    def action_duo_retry_dispatch(self):
        self._duo_check_operator()
        self.lock_for_update()
        if self.duo_stage!="blocked" or self.duo_job_id or not self.duo_request_key:
            raise UserError(_("目前這筆工作不能重送交辦。"))
        self._duo_write({"duo_stage":"pending","duo_checked_at":False})

    def action_duo_refresh(self):
        self._duo_check_operator()
        self.lock_for_update()
        if not self.duo_job_id:
            raise UserError(_("尚無已交辦任務。"))
        try:
            self._duo_sync_one()
        except (DuoUnavailable,DuoRequestError) as exc:
            raise UserError(str(exc)) from exc

    def action_duo_approve(self):
        self._duo_check_operator()
        self.lock_for_update()
        if self.duo_stage!="done" or not self.duo_revision:
            raise UserError(_("需有已交付且具備實測證據的版本才能核准。"))
        try:
            job = agent_request({"action":"get","id":self.duo_job_id})
        except (DuoUnavailable,DuoRequestError) as exc:
            raise UserError(str(exc)) from exc
        values = result_fields(job)
        if values["duo_stage"]!="done" or values["duo_revision"]!=self.duo_revision:
            raise UserError(_("Duo 的工作或證據版本已變更，請等候同步。"))
        try:
            approval = agent_request({"action":"acceptance-confirm-proof","topic":self.duo_topic_id or "odoo-"+self.duo_request_key,
                           "task":job["experiment"]["id"],"revision":self.duo_revision})
        except (DuoUnavailable,DuoRequestError) as exc:
            raise UserError(str(exc)) from exc
        self._duo_write({"duo_approved_revision":self.duo_revision,"duo_approved_by":self.env.uid,
                         "duo_approval_receipt":approval.get("receipt") or False})

    @api.model
    def _cron_duo_sync(self):
        cron = self.env["ir.cron"]
        try:
            self._duo_import_jobs()
        except DuoUnavailable:
            pass
        except DuoRequestError:
            # Older engine versions may not expose discovery yet.
            pass
        domain = [("duo_stage","in",("pending","active","decision","answer_pending","blocked"))]
        records = self.search(domain,
                              order="duo_checked_at asc nulls first,id",limit=12)
        # Reserve a separate bounded batch for finished deliveries. Revocation
        # and approval from Duo must still reach Odoo after the job ends.
        finished = [("duo_stage","=","done"),("duo_job_id","!=",False)]
        deliveries = self.search(finished,order="duo_checked_at asc nulls first,id",limit=4)
        for record in records | deliveries:
            record_domain = finished if record.id in deliveries.ids else domain
            record = record.try_lock_for_update().filtered_domain(record_domain)
            if not record:
                if not cron._commit_progress(1):
                    break
                continue
            try:
                previous_stage = record.duo_stage
                record._duo_sync_one()
            except DuoUnavailable as exc:
                record._duo_write({"duo_result":str(exc),"duo_checked_at":fields.Datetime.now()})
                cron._commit_progress(1)
                break
            except DuoRequestError as exc:
                # Retrying an already submitted job never creates a different request.
                record._duo_write({"duo_result":str(exc),"duo_checked_at":fields.Datetime.now(),
                                   "duo_stage":("blocked" if previous_stage=="pending" else previous_stage)})
            if not cron._commit_progress(1):
                break

    def _duo_import_jobs(self):
        config = self.env["ir.config_parameter"].sudo()
        cursor = int(config.get_param("duo.discovery.cursor","0"))
        batch = agent_request({"action":"odoo-discover","cursor":cursor})
        for item in batch["items"]:
            if self.search_count(["|",("duo_source_job_id","=",item["id"]),("duo_job_id","=",item["id"])]):
                continue
            previous = self.search([("duo_topic_id","=",item["topic"]),("project_id","!=",False)],limit=1)
            project = previous.project_id or self.env["project.project"].create({"name":item["title"][:200]})
            owner = self.env.ref("base.user_admin")
            task = super(ProjectTask,self).create({
                "name":item["goal"][:160], "project_id":project.id,
                "duo_goal":item["goal"],
                "user_ids":[(4,owner.id)] if owner.active else [],
            })
            task._duo_write({"duo_source_job_id":item["id"],"duo_job_id":item["id"],
                             "duo_topic_id":item["topic"],"duo_stage":"active",
                             "duo_sent_goal":item["goal"],"duo_requester_id":owner.id})
        config.set_param("duo.discovery.cursor",str(batch["cursor"]))

    def _duo_sync_one(self):
        if self.duo_stage=="pending":
            job = agent_request(new_job(self.duo_request_key,self.duo_sent_goal,
                                        self.duo_topic_id or None,self.duo_parent_job_id or None))
        elif self.duo_job_id:
            job = agent_request({"action":"get","id":self.duo_job_id})
        else:
            self._duo_write({"duo_checked_at":fields.Datetime.now()})
            return
        priority = int(self.priority=="1")
        if job["state"] not in ("done","stopped") and job.get("priority",0)!=priority:
            job = agent_request({"action":"set-priority","id":job["id"],"priority":priority})
        current = (job.get("assistant") or {}).get("question") or {}
        if self.duo_stage=="answer_pending" and job["state"]=="waiting_user" and current.get("id")==self.duo_question_id:
            job = agent_request({"action":"answer","id":self.duo_job_id,"question_id":self.duo_question_id,
                                 "answer":self.duo_pending_reply})
        values = result_fields(job)
        values.update(approval_fields(values,job.get("approval"),self.duo_approval_receipt,
                                      self.duo_approved_by.id or False))
        if job.get("topic"):
            values["duo_topic_id"]=job["topic"]
        if self.duo_stage=="answer_pending":
            values["duo_pending_reply"] = False
        stage = values["duo_stage"]
        needs_person = stage=="decision" or (stage=="blocked" and job["state"]!="paused")
        activity = self.duo_activity_id.exists()
        if needs_person and (not activity or self.duo_stage!=stage or
                            self.duo_question_id!=values["duo_question_id"]):
            assignees = self.user_ids.filtered(lambda user: user.active and user.has_group("duo_workbench.group_operator"))
            responsible = assignees[:1] or self.duo_requester_id
            if responsible.active:
                activity.unlink()
                todo = self.activity_schedule("mail.mail_activity_data_todo", user_id=responsible.id,
                                              summary=_("Duo 需要你的決策") if stage=="decision"
                                              else _("Duo 執行受阻"),
                                              note=escape(values["duo_question"] or values["duo_result"] or ""))
                values["duo_activity_id"] = todo.id
        elif not needs_person and activity:
            activity.unlink()
            values["duo_activity_id"] = False
        self._duo_write({**values,"duo_checked_at":fields.Datetime.now()})
