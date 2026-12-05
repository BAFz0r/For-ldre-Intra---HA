from __future__ import annotations
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector
from .client import FskintraAuthenticationError, FskintraClient, FskintraError
from .const import CONF_LOGIN_TYPE, CONF_RETENTION_DAYS, CONF_SCAN_INTERVAL, DEFAULT_RETENTION_DAYS, DEFAULT_SCAN_INTERVAL, DOMAIN

class FskintraConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            client = FskintraClient(user_input[CONF_HOST], user_input[CONF_USERNAME], user_input[CONF_PASSWORD], user_input[CONF_LOGIN_TYPE])
            try:
                await self.hass.async_add_executor_job(client.test_connection)
            except FskintraAuthenticationError:
                errors["base"] = "invalid_auth"
            except FskintraError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(f"{user_input[CONF_HOST]}_{user_input[CONF_USERNAME]}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="ForældreIntra", data=user_input)
        schema = vol.Schema({
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_USERNAME): str,
            vol.Required(CONF_PASSWORD): str,
            vol.Required(CONF_LOGIN_TYPE, default="uni"): selector.SelectSelector(selector.SelectSelectorConfig(options=["uni", "alm"])),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return FskintraOptionsFlow()

class FskintraOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_SCAN_INTERVAL, default=self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)): vol.All(int, vol.Range(min=10, max=1440)),
            vol.Required(CONF_RETENTION_DAYS, default=self.config_entry.options.get(CONF_RETENTION_DAYS, DEFAULT_RETENTION_DAYS)): vol.All(int, vol.Range(min=1, max=3650)),
        }))
