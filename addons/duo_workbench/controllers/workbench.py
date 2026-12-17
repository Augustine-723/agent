from odoo import http
from odoo.http import Response, request

from ..bridge import error, relay


class DuoWorkbench(http.Controller):

    @http.route(["/duo/", "/duo/<path:resource>"], type="http", auth="user",
                methods=["GET", "POST"], csrf=False, sitemap=False)
    def open_workbench(self, resource="", **_params):
        # The existing frontend sends JSON and uploads directly. relay checks
        # the exact request Origin for each write in place of a form CSRF token.
        if request.env.user.has_group("duo_workbench.group_operator"):
            status, media, body, close = relay(request.httprequest, resource)
        else:
            status, media, body, close = error(403, "需要 Duo 工作台操作員權限")
        response = Response(
            body, status=status, content_type=media,
            headers={"Cache-Control":"no-store", "X-Frame-Options":"DENY", "X-Content-Type-Options":"nosniff"},
        )
        if close:
            response.call_on_close(close)
        return response
