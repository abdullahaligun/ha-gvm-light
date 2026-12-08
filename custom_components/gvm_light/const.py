"""Constants for the GVM Light integration."""

DOMAIN = "gvm_light"

CONF_DEVICE_TYPE = "device_type"

# Close the Bluetooth connection when the light has not been used for this long,
# so the adapter's connection slot is free for other devices.
IDLE_DISCONNECT_SECONDS = 60

# The longest a command may take, connecting included. Connecting through a busy
# adapter (a Raspberry Pi shares one radio between Wi-Fi and Bluetooth) can take
# several retries.
COMMAND_TIMEOUT_SECONDS = 60

# A short gap between packets; the light drops packets that arrive back to back.
PACKET_GAP_SECONDS = 0.03

# How long to wait for the light to answer a state question.
REPLY_TIMEOUT_SECONDS = 5

# How often to ask the light for its state, so changes made on the light itself
# show up. Each refresh holds a Bluetooth connection for about a minute.
CONF_REFRESH_MINUTES = "refresh_minutes"
DEFAULT_REFRESH_MINUTES = 5

# Keep the Bluetooth connection open so commands go out at once. Turn it off to
# use the GVM phone app, which needs the light's only connection.
CONF_KEEP_CONNECTED = "keep_connected"
DEFAULT_KEEP_CONNECTED = True

# Ask the light what it is doing (after connecting and every few minutes). Some
# lights stop answering and drop off Bluetooth after such questions; turning this
# off sends only commands, and Home Assistant shows the state it last sent.
CONF_READ_STATE = "read_state"
DEFAULT_READ_STATE = True
