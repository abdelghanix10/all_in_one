from odoo import api, Command, fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    aio_active = fields.Boolean(
        string='Access All In One',
        default=False,
        help='Activate All In One ERP access for this user.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        admin_group = self.env.ref('base.group_system', raise_if_not_found=False)
        internal_group = self.env.ref('base.group_user', raise_if_not_found=False)
        user_group = self.env.ref('all_in_one.group_all_in_one_user', raise_if_not_found=False)
        mgr_group = self.env.ref('all_in_one.group_all_in_one_manager', raise_if_not_found=False)

        for user, vals in zip(users, vals_list):
            is_admin = bool(admin_group and admin_group in user.all_group_ids)
            if is_admin and not vals.get('aio_active'):
                write_vals = {'aio_active': True}
                if mgr_group and mgr_group not in user.all_group_ids:
                    write_vals['group_ids'] = [Command.link(mgr_group.id)]
                user.with_context(aio_skip_sync=True).sudo().write(write_vals)
            elif vals.get('aio_active') and user_group and internal_group in user.all_group_ids:
                if user_group not in user.all_group_ids:
                    user.with_context(aio_skip_sync=True).sudo().write({
                        'group_ids': [Command.link(user_group.id)],
                    })
        return users

    def write(self, vals):
        res = super().write(vals)
        if self.env.context.get('aio_skip_sync'):
            return res

        internal_group = self.env.ref('base.group_user', raise_if_not_found=False)
        user_group = self.env.ref('all_in_one.group_all_in_one_user', raise_if_not_found=False)
        mgr_group = self.env.ref('all_in_one.group_all_in_one_manager', raise_if_not_found=False)

        if 'aio_active' in vals:
            for user in self:
                if vals['aio_active']:
                    if (user_group and internal_group in user.all_group_ids
                            and user_group not in user.all_group_ids):
                        user.with_context(aio_skip_sync=True).sudo().write({
                            'group_ids': [Command.link(user_group.id)],
                        })
                else:
                    cmds = []
                    if mgr_group and mgr_group in user.group_ids:
                        cmds.append(Command.unlink(mgr_group.id))
                    if user_group and user_group in user.group_ids:
                        cmds.append(Command.unlink(user_group.id))
                    if cmds:
                        user.with_context(aio_skip_sync=True).sudo().write({'group_ids': cmds})
        elif any(k == 'group_ids' or k.startswith(('field_', 'sel_groups_', 'in_group_')) for k in vals):
            # Odoo 20 stores only explicitly assigned groups in `group_ids`;
            # implied groups (e.g. User implied by Manager) live in `all_group_ids`.
            if user_group:
                for user in self:
                    has_access = user_group in user.all_group_ids
                    if user.aio_active != has_access:
                        user.with_context(aio_skip_sync=True).sudo().write({'aio_active': has_access})
        return res

    @api.model
    def _aio_init_admin_active(self):
        ICP = self.env['ir.config_parameter'].sudo()
        if ICP.get_str('all_in_one.admin_active_v3_initialized', ''):
            return

        admin_group = self.env.ref('base.group_system', raise_if_not_found=False)
        internal_group = self.env.ref('base.group_user', raise_if_not_found=False)
        user_group = self.env.ref('all_in_one.group_all_in_one_user', raise_if_not_found=False)
        mgr_group = self.env.ref('all_in_one.group_all_in_one_manager', raise_if_not_found=False)

        # Remove the old forced implication so "No" is selectable.
        if admin_group and mgr_group and mgr_group in admin_group.implied_ids:
            admin_group.sudo().write({'implied_ids': [Command.unlink(mgr_group.id)]})

        # Admins: Access All In One = True + Manager.
        if admin_group:
            admins = self.sudo().search([('group_ids', 'in', admin_group.ids)])
            for admin in admins:
                write_vals = {'aio_active': True}
                if mgr_group and mgr_group not in admin.all_group_ids:
                    write_vals['group_ids'] = [Command.link(mgr_group.id)]
                admin.with_context(aio_skip_sync=True).write(write_vals)

        # Repair existing users whose checkbox was out of sync with their groups.
        if user_group and internal_group:
            users = self.sudo().search([('all_group_ids', 'in', internal_group.ids)])
            for user in users:
                if admin_group and admin_group in user.all_group_ids:
                    continue
                has_access = user_group in user.all_group_ids
                if user.aio_active != has_access:
                    user.with_context(aio_skip_sync=True).write({'aio_active': has_access})

        ICP.set_str('all_in_one.admin_active_v3_initialized', '1')
