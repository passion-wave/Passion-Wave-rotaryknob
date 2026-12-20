#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>

#include <esp_heap_caps.h>

#include "orbit_model.h"
#include "orbit_assets.h"
#include "esphome/components/font/font.h"
#include "esphome/components/image/image.h"

namespace orbit {

// Page, the menus and the swipe orders are in orbit_model.h (host tested).
constexpr int page_number(Page page) {
  switch (page) {
    case Page::Standby: return 7;
    case Page::Radar: return 8;
    case Page::Menu: return 25;
    case Page::Profiles: return 26;
    case Page::Avatars: return 27;
    case Page::System: return 28;
    default: return 20 + static_cast<int>(page);
  }
}

enum class Input {
  None, Open, Back, Toggle, Extra, Library, Previous, Next, LightTarget,
  Brightness, Kelvin, Timer, TimerReset, Alarm, Radar, Photos, House, Settings,
  Profiles, FocusPrevious, FocusNext, Avatars, ChooseAvatar,
  Cover,  // beta.4: the small cover on the media page opens the full-screen cover
  TimeSelect,  // beta.5: tab or digit chosen on the Time page (haptic only)
  // beta.12 (PW-UI-011): factory reset on the System page.
  ResetTitle, ResetConfirm, ResetCancel,
};

// beta.5: what the System page and the battery caption show.
struct SystemInfo {
  bool wifi{false};
  std::string ip;
  bool ha{false};
  std::string version;
  bool haptic{true};
  int battery{-1};  // percent, -1 unknown
  bool charging{false};
  bool operator==(const SystemInfo &o) const {
    return wifi == o.wifi && ip == o.ip && ha == o.ha && version == o.version && haptic == o.haptic &&
           battery == o.battery && charging == o.charging;
  }
};

struct Forecast {
  int temperature{-100};
  int low{-100};
  int high{-100};
  int rain{-1};  // beta.5: rain of the day in tenths of mm (met.no has no probability)
  Icon icon{Icon::ALERT};
};

struct Typography {
  const lv_font_t *hero;
  const lv_font_t *unit;
  const lv_font_t *title;
  const lv_font_t *label;
  const lv_font_t *caption;
  int hero_size;
  int unit_size;
  int cap_percent;
};

inline constexpr std::array<std::string_view, 4> buddy_avatars{
    "Junge · Blond", "Junge · Braun", "Mädchen · Blond", "Mädchen · Braun"};

class Display {
 public:
  void build(lv_obj_t *parent, const std::array<Typography, 5> &type,
             esphome::image::Image *glass_night, esphome::image::Image *glass_day,
             esphome::image::Image *glass_sheen,
             const std::array<esphome::image::Image *, buddy_avatars.size()> &avatars) {
    if (this->object_) return;
    this->type_ = type;
    this->walls_ = {glass_night->get_lv_image_dsc(), glass_day->get_lv_image_dsc()};
    this->sheen_ = glass_sheen->get_lv_image_dsc();
    for (size_t i = 0; i < avatars.size(); ++i)
      this->avatars_[i] = avatars[i]->get_lv_image_dsc();
    for (size_t theme = 0; theme < this->icons_.size(); ++theme) {
      for (size_t icon = 0; icon < this->icons_[theme].size(); ++icon) {
        auto &descriptor = this->icons_[theme][icon];
        descriptor.header.magic = LV_IMAGE_HEADER_MAGIC;
        descriptor.header.cf = LV_COLOR_FORMAT_A8;
        descriptor.header.w = icon_size;
        descriptor.header.h = icon_size;
        descriptor.header.stride = icon_size;
        descriptor.data_size = icon_size * icon_size;
        descriptor.data = icon_masks[theme][icon];
      }
    }
    this->object_ = lv_obj_create(parent);
    lv_obj_remove_style_all(this->object_);
    lv_obj_set_size(this->object_, 360, 360);
    lv_obj_clear_flag(this->object_, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(this->object_, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(this->object_, &Display::draw_event, LV_EVENT_DRAW_MAIN, this);
    this->visible(false);
  }

  bool built() const { return this->object_ != nullptr; }
  bool visible() const { return this->object_ && !lv_obj_has_flag(this->object_, LV_OBJ_FLAG_HIDDEN); }
  void visible(bool visible) {
    if (!this->object_ || this->visible() == visible) return;
    if (visible) lv_obj_clear_flag(this->object_, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(this->object_, LV_OBJ_FLAG_HIDDEN);
  }
  Page page() const { return this->page_; }
  Page last_primary() const { return this->last_primary_; }
  const Profile &profile() const { return this->profile_; }
  int backlight(bool standby = false) const {
    // beta.5: the parent's brightness (web interface) scales the theme's level;
    // beta.11 (PW-UI-010): in the night window the night target applies.
    return backlight_level(palettes[this->profile_.index].backlight, this->backlight_scale_, standby,
                           this->night_ ? this->night_percent_ : -1);
  }
  // beta.11: brightness from the web interface or the knob, 10-100 % of the theme level.
  void brightness(int percent) {
    percent = std::clamp(percent, brightness_minimum, 100);
    if (percent == this->backlight_scale_) return;
    this->backlight_scale_ = percent;
    if (this->page_ == Page::System) this->dirty();
  }
  // beta.11 (PW-UI-010): whether the night window is active and its target;
  // true when the backlight has to be applied again.
  bool night(bool active, int percent) {
    percent = std::clamp(percent, night_brightness_minimum, 100);
    if (active == this->night_ && percent == this->night_percent_) return false;
    this->night_ = active;
    this->night_percent_ = percent;
    // beta.13 (PW-UI-013): the clock changes its colours with the window.
    if (this->page_ == Page::System || this->page_ == Page::Standby) this->dirty();
    return true;
  }
  // beta.12 (PW-UI-011): the factory reset dialog of the System page.
  bool reset_title_tap(uint32_t now, int code) {
    if (!this->reset_.title_tap(now, code)) return false;
    this->dirty();
    return true;
  }
  bool reset_open() const { return this->reset_.open(); }
  void reset_turn(int steps) {
    const int before = this->reset_.dial;
    this->reset_.turn(steps);
    if (this->reset_.dial != before) this->dirty();
  }
  bool reset_confirm() {
    if (!this->reset_.confirm()) return false;
    this->dirty();
    return true;
  }
  void reset_failed() {
    this->reset_.fail();
    if (this->page_ == Page::System) this->dirty();
  }
  void reset_cancel() {
    if (!this->reset_.open()) return;
    this->reset_.cancel();
    this->dirty();
  }
  bool night_active() const { return this->night_; }
  int night_percent() const { return this->night_percent_; }
  int brightness_setting() const { return this->backlight_scale_; }
  const Palette &palette() const { return this->col(); }
  const Typography &typography() const { return this->type(); }
  int control_radius(int height) const {
    constexpr int radii[] = {99, 9, 4, 99, 99};
    return std::min(height / 2, radii[this->profile_.theme()]);
  }

  void style_modal(lv_obj_t *panel) const {
    this->style_auxiliary_page(panel, panel);
    lv_obj_set_style_bg_color(panel, lv_color_hex(composite_on_background(this->col().surface)), LV_PART_MAIN);
    lv_obj_set_style_border_color(panel, lv_color_hex(composite_on_background(this->col().line)), LV_PART_MAIN);
    lv_obj_set_style_radius(panel, this->control_radius(64), LV_PART_MAIN);
    lv_obj_clear_flag(panel, LV_OBJ_FLAG_SCROLLABLE);
    for (uint32_t i = 0; i < lv_obj_get_child_count(panel); ++i) {
      auto *child = lv_obj_get_child(panel, i);
      if (lv_obj_check_type(child, &lv_button_class)) {
        lv_obj_set_style_radius(child, this->control_radius(lv_obj_get_style_height(child, LV_PART_MAIN)),
                                LV_PART_MAIN);
        lv_obj_set_style_shadow_width(child, 0, LV_PART_MAIN);
      }
    }
  }

  void reveal_modal(lv_obj_t *panel) const {
    lv_obj_move_foreground(panel);
    if (!lv_obj_has_flag(panel, LV_OBJ_FLAG_HIDDEN)) return;
    lv_obj_clear_flag(panel, LV_OBJ_FLAG_HIDDEN);
    lv_anim_t motion;
    lv_anim_init(&motion);
    lv_anim_set_var(&motion, panel);
    lv_anim_set_values(&motion, 10, 0);
    lv_anim_set_duration(&motion, std::min(190, this->geometry().screen_ms));
    lv_anim_set_path_cb(&motion, lv_anim_path_ease_out);
    lv_anim_set_exec_cb(&motion, [](void *object, int32_t offset) {
      lv_obj_set_style_translate_y(static_cast<lv_obj_t *>(object), offset, LV_PART_MAIN);
    });
    lv_anim_start(&motion);
  }

  uint32_t composite_on_background(Ink ink) const {
    // LVGL controls have solid fills. Preserve the design token's alpha
    // by compositing it over the profile background before applying it.
    if (ink.opacity == LV_OPA_COVER) return ink.rgb;
    return mix(ink, this->col().bg, (ink.opacity * 100 + 127) / 255).rgb;
  }

  void style_auxiliary_page(lv_obj_t *screen, lv_obj_t *background) const {
    if (!this->built()) return;
    const auto &color = this->col();
    lv_obj_set_style_bg_color(background, lv_color_hex(color.bg.rgb), LV_PART_MAIN);
    for (uint32_t i = 0; i < lv_obj_get_child_count(screen); ++i) {
      auto *child = lv_obj_get_child(screen, i);
      if (child == background) continue;
      if (lv_obj_check_type(child, &lv_label_class)) {
        const auto *font = lv_obj_get_style_text_font(child, LV_PART_MAIN);
        const Ink text = font && font->line_height <= 18 ? color.fg2 : color.fg1;
        lv_obj_set_style_text_color(child, lv_color_hex(text.rgb), LV_PART_MAIN);
      } else if (lv_obj_check_type(child, &lv_button_class)) {
        // Image and gesture hit areas with no fill stay invisible.
        if (lv_obj_get_style_bg_opa(child, LV_PART_MAIN) == LV_OPA_TRANSP) continue;
        style_control(child);
      } else if (lv_obj_check_type(child, &lv_obj_class) &&
                 lv_obj_get_style_bg_opa(child, LV_PART_MAIN) != LV_OPA_TRANSP &&
                 lv_obj_get_style_width(child, LV_PART_MAIN) >= 96) {
        lv_obj_set_style_bg_color(child, lv_color_hex(composite_on_background(color.surface)), LV_PART_MAIN);
        lv_obj_set_style_bg_opa(child, LV_OPA_COVER, LV_PART_MAIN);
        lv_obj_set_style_border_color(child, lv_color_hex(composite_on_background(color.line)), LV_PART_MAIN);
      }
    }
  }

  void style_control(lv_obj_t *button, bool selected = false) const {
    const auto &color = this->col();
    const auto foreground = selected ? color.onAccent : color.fg1;
    lv_obj_set_style_bg_color(button, lv_color_hex(composite_on_background(selected ? color.accent : color.surfaceHi)), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(button, LV_OPA_COVER, LV_PART_MAIN);
    lv_obj_set_style_border_width(button, selected ? 0 : 1, LV_PART_MAIN);
    lv_obj_set_style_border_color(button, lv_color_hex(composite_on_background(color.line)), LV_PART_MAIN);
    for (uint32_t i = 0; i < lv_obj_get_child_count(button); ++i) {
      auto *child = lv_obj_get_child(button, i);
      if (lv_obj_check_type(child, &lv_label_class))
        lv_obj_set_style_text_color(child, lv_color_hex(foreground.rgb), LV_PART_MAIN);
    }
  }

  bool kelvin_selected() const { return this->kelvin_selected_; }
  bool light_ready() const { return this->light_ready_; }
  bool media_ready() const { return this->media_ready_; }
  bool playing() const { return this->playing_; }

  void set_profile(int index) {
    if (index < 0 || index >= static_cast<int>(profiles.size()) || index == this->profile_.index) return;
    this->profile_.index = index;
    this->focus_ = this->menu_index(this->last_primary_);
    this->dirty();
  }

  void set_buddy_volume_limit(bool day, int percent) {
    int &limit = day ? this->profile_.buddy_day_volume_limit : this->profile_.buddy_night_volume_limit;
    limit = std::clamp(percent, 0, 100);
    this->dirty();
  }

  void show(Page page, int direction = 1) {
    if (!this->built()) return;
    this->visible(true);
    if (this->page_ == page) return;
    this->previous_ = this->page_;
    this->previous_value_ = this->value_;
    this->previous_focus_ = this->focus_;
    if (page == Page::Menu) this->focus_ = this->menu_index(this->last_primary_);
    if (page == Page::Profiles) this->profile_focus_ = this->profile_.index;
    if (page == Page::Avatars) this->avatar_focus_ = this->avatar_;
    if (page == Page::System) {
      this->marquee_start_ = lv_tick_get();
      this->reset_.cancel();  // beta.12: the reset dialog never reopens by itself
    }
    this->page_ = page;
    if (page <= Page::More) this->last_primary_ = page;
    this->last_rot_ = 0;
    this->transition_ = lv_tick_get();
    this->direction_ = direction;
    // The outgoing page keeps its own value. The incoming ring starts at
    // its own domain value, with the sweep theme animating up from zero.
    this->value_target_ = this->target_value();
    this->value_ = this->geometry().motion == Motion::Sweep ? 0.0f : this->value_target_;
    this->value_from_ = this->value_;
    this->value_tick_ = this->transition_;
    this->dirty();
  }

  Page menu_target() const { return this->menu_page(this->focus_); }
  int profile_target() const { return this->profile_focus_; }
  int avatar() const { return this->avatar_; }
  int avatar_target() const { return this->avatar_focus_; }
  void set_avatar(int index) {
    if (index < 0 || index >= static_cast<int>(buddy_avatars.size()) || index == this->avatar_) return;
    this->avatar_ = index;
    this->dirty();
  }
  int day() const { return this->day_; }
  void focus(int delta) {
    if (this->page_ == Page::Menu) {
      const int next = std::clamp(this->focus_ + delta, 0, this->menu_size() - 1);
      if (next == this->focus_) return;
      this->previous_focus_ = this->focus_;
      this->focus_ = next;
      if (this->profile_.theme() == 3) {
        this->previous_ = Page::Menu;
        this->transition_ = lv_tick_get();
      }
      this->focus_tick_ = lv_tick_get();
    } else if (this->page_ == Page::Profiles) {
      this->profile_focus_ = std::clamp(this->profile_focus_ + delta, 0, 9);
    } else if (this->page_ == Page::Avatars) {
      this->avatar_focus_ = std::clamp(this->avatar_focus_ + delta, 0,
                                     static_cast<int>(buddy_avatars.size()) - 1);
    }
    this->dirty();
  }

  Page swipe_target(int direction) const {
    if (this->profile_.buddy()) return adjacent_page(buddy_swipe, this->page_, direction);
    return adjacent_page(adult_swipe, this->page_, direction);
  }

  Input tap(int x, int y) {
    const auto near = [=](int cx, int cy, int r) {
      return (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r;
    };
    switch (this->page_) {
      case Page::Standby: return Input::Back;
      case Page::Menu:
        if (this->profile_.theme() == 1) {
          if (y >= 74 && y <= 138) return Input::FocusPrevious;
          if (y >= 222 && y <= 286) return Input::FocusNext;
        } else if (this->profile_.theme() != 3) {
          for (int i = 0; i < this->menu_size(); ++i) {
            const auto point = polar(this->profile_.buddy() ? 116 : 122, this->menu_angle(i));
            if (near(point.x, point.y, 33)) {
              this->focus_ = i;
              return Input::Open;
            }
          }
        }
        return near(180, 180, 80) ? Input::Open : Input::None;
      case Page::Profiles:
        if (y < 145) return Input::FocusPrevious;
        if (y > 215) return Input::FocusNext;
        return Input::Open;
      case Page::Light:
        if (near(180, 92, 48)) return Input::LightTarget;
        if (near(180, 186, 70)) return Input::Toggle;
        if (y >= 262 && y <= 327) {
          if (x >= 114 && x < 180) return Input::Brightness;
          if (x >= 180 && x <= 246) return Input::Kelvin;
          if (near(274, 258, 37)) return Input::Extra;
        }
        if (near(274, 258, 33)) return Input::Extra;
        return Input::None;
      case Page::Media: {
        const int controls_y = this->media_controls_y();
        if (x >= 79 && x <= 167 && y >= controls_y - 20 && y <= controls_y + 23)
          return Input::Library;
        if (near(180, 212, 43)) return Input::Toggle;
        if (near(92, 212, 32)) return Input::Previous;
        if (near(268, 212, 32)) return Input::Next;
        if (near(255, controls_y, 32)) return Input::Extra;
        if (this->media_ready_ && !this->title_.empty() && this->has_cover() && near(180, 58, 40))
          return Input::Cover;
        return Input::None;
      }
      case Page::Weather:
        if (near(weather_details_x, weather_details_y, touch_radius)) return Input::Extra;
        if (this->profile_.buddy() && x >= 62 && x <= 167 && y >= 93 && y <= 239)
          return Input::Avatars;
        if (near(180, 186, 72) ||
            (this->profile_.buddy() && (near(226, 149, 62) || near(180, 292, 36)))) {
          this->day_ = (this->day_ + 1) % 3;
          this->day_tick_ = this->day_ == 0 ? 0 : lv_tick_get();
          this->dirty();
        }
        return Input::None;
      case Page::Time: {
        if (y >= time_tabs_y - 24 && y <= time_tabs_y + 24 && x >= 70 && x <= 290) {
          const bool alarm = x >= center;
          if (alarm != this->alarm_view_ || this->time_field_ >= 0) {
            this->alarm_view_ = alarm;
            this->time_field_ = -1;
            this->dirty();
          }
          return Input::TimeSelect;
        }
        if (y >= 116 && y <= 222 && x >= 60 && x <= 300) {
          if (!this->alarm_view_ && (this->running_ || this->finished_)) return Input::Timer;
          const int field = x < center ? 0 : 1;
          this->time_field_ = this->time_field_ == field ? -1 : field;
          this->time_field_tick_ = lv_tick_get();
          this->dirty();
          return Input::TimeSelect;
        }
        const bool button_row = y >= time_button_y - 26 && y <= time_button_y + 26;
        if (this->alarm_view_) {
          if (button_row && x >= 95 && x <= 265) return Input::Alarm;
          return Input::None;
        }
        if (near(time_reset_x, time_button_y, 30)) return Input::TimerReset;
        if (button_row && x >= 120 && x <= 245) return Input::Timer;
        return Input::None;
      }
      case Page::More:
        if (!this->ha_) {
          if (this->radar_direct_) {  // beta.6: Radar and System side by side
            if (near(110, 150, touch_radius + 12)) return Input::Radar;
            if (near(250, 150, touch_radius + 12)) return Input::Settings;
          } else if (near(center, 150, touch_radius + 12)) {
            return Input::Settings;
          }
          if (!this->profile_.buddy() && near(180, 284, 34)) return Input::Profiles;
          return Input::None;
        }
        if (!this->house_ && near(center, 207, touch_radius + 12)) return Input::Settings;
        if (!this->house_ && y > 170 && y <= 250) return Input::None;
        if (x >= 75 && x <= 145 && y >= 91 && y <= 250)
          return y <= 170 ? Input::Radar : Input::House;
        if (x >= 215 && x <= 285 && y >= 91 && y <= 250)
          return y <= 170 ? Input::Photos : Input::Settings;
        if (!this->profile_.buddy() && near(180, 284, 34)) return Input::Profiles;
        return Input::None;
      case Page::Radar: return Input::Back;
      case Page::System:
        // beta.12 (PW-UI-011): the factory reset dialog takes every tap.
        if (this->reset_.open()) {
          using Stage = FactoryReset::Stage;
          if (this->reset_.stage == Stage::Waiting) return Input::None;
          if (this->reset_.stage == Stage::Failed) return Input::ResetCancel;
          if (this->reset_.armed() && y >= system_toggle_y - 26 && y <= system_toggle_y + 26 && x >= 90 &&
              x <= 270)
            return Input::ResetConfirm;
          if (near(center, system_home_y, 34)) return Input::ResetCancel;
          return Input::None;
        }
        if (y >= 58 && y <= 106 && x >= 100 && x <= 260) return Input::ResetTitle;
        if (near(center, system_home_y, 34)) return Input::Back;
        if (y >= system_toggle_y - 26 && y <= system_toggle_y + 26 && x >= 100 && x <= 260) return Input::Toggle;
        return Input::None;
      case Page::Avatars:
        if (near(180, 304, 31)) return Input::Back;
        for (size_t i = 0; i < buddy_avatars.size(); ++i) {
          if (std::abs(x - avatar_column(i)) > 47 || std::abs(y - avatar_row(i)) > 42) continue;
          this->avatar_focus_ = i;
          return Input::ChooseAvatar;
        }
        return Input::None;
    }
    return Input::None;
  }

  void light(const char *name, int brightness, bool on) {
    if (this->lamp_ == name && brightness == this->brightness_ && on == this->on_) return;
    this->lamp_ = name;
    this->brightness_ = brightness;
    this->on_ = on;
    if (this->page_ == Page::Light || this->page_ == Page::Menu) this->dirty();
  }

  void light_target(bool ready, const Temperature &temperature) {
    if (this->light_ready_ != ready || this->temperature_.current != temperature.current ||
        this->temperature_.minimum != temperature.minimum || this->temperature_.maximum != temperature.maximum) {
      this->light_ready_ = ready;
      this->temperature_ = temperature;
      if (!temperature.supported()) this->kelvin_selected_ = false;
      if (this->page_ == Page::Light) this->dirty();
    }
  }

  void select_kelvin(bool enabled) {
    this->kelvin_selected_ = enabled && this->temperature_.supported();
    this->dirty();
  }

  void media(const char *title, const char *artist, int volume, bool playing) {
    this->media_volume(volume);
    if (this->title_ == title && this->artist_ == artist && this->playing_ == playing) return;
    this->title_ = title;
    this->artist_ = artist;
    this->playing_ = playing;
    if (this->page_ == Page::Media || this->page_ == Page::Menu || this->page_ == Page::Standby) this->dirty();
  }

  // 4.1: cover of the current media; nullptr while it is not decoded. The
  // decoders keep one descriptor address and swap the pixels, so `key` (the
  // loaded URLs) tells when the picture changed.
  void cover(const lv_image_dsc_t *small, const lv_image_dsc_t *large, const std::string &key) {
    if (small == this->cover_small_ && large == this->cover_large_ && key == this->cover_key_) return;
    this->cover_small_ = small;
    this->cover_large_ = large;
    this->cover_key_ = key;
    this->disc_small_.build(small != nullptr ? small : large);
    this->disc_large_.build(large != nullptr ? large : small);
    if (this->page_ == Page::Media || this->page_ == Page::Standby) this->dirty();
  }
  // 4.1: a radio station has no tracks; Previous/Next are drawn disabled.
  void media_skip(bool enabled) {
    if (this->skip_enabled_ == enabled) return;
    this->skip_enabled_ = enabled;
    if (this->page_ == Page::Media) this->dirty();
  }
  void system(const SystemInfo &info) {
    if (info == this->system_) return;
    const bool battery_changed = info.battery != this->system_.battery || info.charging != this->system_.charging;
    this->system_ = info;
    if (this->page_ == Page::System || battery_changed) this->dirty();
  }

  void ha_available(bool available) {
    if (this->ha_ == available) return;
    this->ha_ = available;
    this->focus_ = std::clamp(this->focus_, 0, this->menu_size() - 1);
    this->dirty();
  }
  bool ha_available() const { return this->ha_; }
  void radar_direct(bool available) {
    if (this->radar_direct_ == available) return;
    this->radar_direct_ = available;
    this->focus_ = std::clamp(this->focus_, 0, this->menu_size() - 1);
    this->dirty();
  }
  // 4.1.0 (PW-HA-008): the House page only with a floor plan in Home Assistant.
  void house(bool available) {
    if (this->house_ == available) return;
    this->house_ = available;
    this->dirty();
  }
  // Rain of the next three hours in tenths of mm, -1 = unknown.
  int rain_total() const {
    int total = 0;
    for (const int value : this->rain_hours_) {
      if (value < 0) return -1;
      total += value;
    }
    return total;
  }
  bool has_cover() const { return this->disc_small_.ready || this->disc_large_.ready; }
  // Screensaver with the playing cover: a horizontal swipe skips tracks
  // there (TurnPilot benchmark) instead of leaving it.
  bool standby_cover_skips() const { return this->has_cover() && !this->title_.empty() && this->skip_enabled_; }

  // 4.1 beta.4: the full-screen cover shows the volume with the media page's
  // own indicator, so it looks exactly like the active theme's slider.
  lv_obj_t *build_cover_volume(lv_obj_t *parent) {
    if (this->cover_volume_) return this->cover_volume_;
    auto *object = lv_obj_create(parent);
    lv_obj_remove_style_all(object);
    lv_obj_set_size(object, 360, 360);
    lv_obj_set_pos(object, 0, 0);
    lv_obj_clear_flag(object, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_clear_flag(object, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(object, &Display::cover_volume_event, LV_EVENT_DRAW_MAIN, this);
    lv_obj_add_flag(object, LV_OBJ_FLAG_HIDDEN);
    this->cover_volume_ = object;
    return object;
  }
  void cover_volume(int volume) {
    if (this->cover_volume_value_ == volume) return;
    this->cover_volume_value_ = volume;
    if (this->cover_volume_ && !lv_obj_has_flag(this->cover_volume_, LV_OBJ_FLAG_HIDDEN))
      lv_obj_invalidate(this->cover_volume_);
  }

  void media_volume(int volume) {
    if (this->volume_ == volume) return;
    this->volume_ = volume;
    if (this->page_ == Page::Media || this->page_ == Page::Menu ||
        (this->page_ == Page::Weather && this->weather_volume_tick_ != 0))
      this->dirty();
  }

  void media_ready(bool ready) {
    if (this->media_ready_ == ready) return;
    this->media_ready_ = ready;
    if (this->page_ == Page::Media) this->dirty();
  }

  void forecast(const std::array<Forecast, 3> &value) {
    for (size_t i = 0; i < value.size(); ++i) {
      const auto &prior = this->forecast_[i];
      const auto &next = value[i];
      if (prior.temperature != next.temperature || prior.low != next.low ||
          prior.high != next.high || prior.rain != next.rain || prior.icon != next.icon) {
        this->forecast_ = value;
        if (this->page_ == Page::Weather || this->page_ == Page::Standby || this->page_ == Page::Menu)
          this->dirty();
        return;
      }
    }
  }

  // beta.5: rain of the next hours (tenths of mm per hour, -1 unknown) for
  // the right arc of the weather page.
  void rain_hours(const std::array<int, 3> &value) {
    if (value == this->rain_hours_) return;
    this->rain_hours_ = value;
    if (this->page_ == Page::Weather) this->dirty();
  }
  // beta.5: turning on the weather page changes the volume (central rule:
  // turn = volume everywhere); the page shows the theme's volume indicator
  // for a moment instead of its temperature and rain arcs.
  bool weather_volume_visible() const { return this->weather_volume_tick_ != 0; }
  // beta.5: place of the Sonos Direkt weather, drawn very small.
  void place(const std::string &value) {
    if (value == this->place_) return;
    this->place_ = value;
    if (this->page_ == Page::Weather) this->dirty();
  }

  void time(const char *clock, const char *date, int minute) {
    if (this->clock_ == clock && this->date_ == date && this->minute_ == minute) return;
    this->clock_ = clock;
    this->date_ = date;
    this->minute_ = minute;
    if (this->page_ == Page::Standby) this->dirty();
  }

  void timer(int seconds, bool running, bool finished, int hour, int minute, bool alarm) {
    if (this->timer_ == seconds && this->running_ == running && this->finished_ == finished &&
        this->alarm_hour_ == hour && this->alarm_minute_ == minute && this->alarm_ == alarm) return;
    this->timer_ = seconds;
    this->running_ = running;
    this->finished_ = finished;
    this->alarm_hour_ = hour;
    this->alarm_minute_ = minute;
    this->alarm_ = alarm;
    if (this->page_ == Page::Time) this->dirty();
    else this->dirty_strip(14, 80);  // beta.5: the timer/alarm badge (y 34, media 62)
  }

  // beta.5 (test 3): the Time page has two tabs, Timer and Wecker. A tap on
  // the digits selects minutes/seconds (hours/minutes); turning sets them.
  bool alarm_view() const { return this->alarm_view_; }
  int time_field() const { return this->page_ == Page::Time ? this->time_field_ : -1; }
  void time_touch() { this->time_field_tick_ = lv_tick_get(); }

  void rotated() {
    this->last_rot_ = lv_tick_get();
    if (this->page_ == Page::Weather) {
      this->weather_volume_tick_ = this->last_rot_;
      if (this->day_tick_ != 0) this->day_tick_ = this->last_rot_;
    }
    this->dirty();
  }

  void pending(bool light, bool media) {
    if (this->light_pending_ == light && this->media_pending_ == media) return;
    this->light_pending_ = light;
    this->media_pending_ = media;
    if (this->page_ == Page::Light || this->page_ == Page::Media) this->dirty();
  }

  void tick() {
    if (!this->visible()) return;
    const uint32_t now = lv_tick_get();
    const float target = this->target_value();
    if (target != this->value_target_) {
      this->value_from_ = this->value_;
      this->value_target_ = target;
      this->value_tick_ = now;
    }
    if (now - this->last_frame_ < 30) return;
    this->last_frame_ = now;
    if (this->focus_tick_ != 0) {
      if (now - this->focus_tick_ >= static_cast<uint32_t>(this->geometry().value_ms))
        this->focus_tick_ = 0;
      this->dirty();
    }
    if (this->transition_ != 0) {
      if (now - this->transition_ >= static_cast<uint32_t>(this->geometry().screen_ms))
        this->transition_ = 0;
      this->dirty();
    }
    if (this->value_ != target) {
      const float previous = this->value_;
      const float phase = std::min(1.0f, (now - this->value_tick_) / static_cast<float>(this->geometry().value_ms));
      const float rest = 1 - phase;
      this->value_ = target + (this->value_from_ - target) * rest * rest * rest;
      this->dirty_value(previous, this->value_);
    }
    // beta.5: a chosen timer/alarm digit lets go after 8 s without input.
    if (this->time_field_ >= 0 && (this->page_ != Page::Time || now - this->time_field_tick_ >= 8000)) {
      this->time_field_ = -1;
      this->dirty();
    }
    // beta.5: the running firmware line on the System page.
    if (this->page_ == Page::System && this->marquee_y_ >= 0 && this->transition_ == 0 &&
        now - this->marquee_frame_ >= 50) {
      this->marquee_frame_ = now;
      lv_area_t strip;
      lv_obj_get_coords(this->object_, &strip);
      strip.y1 += this->marquee_y_ - 14;
      strip.y2 = strip.y1 + 28;
      lv_obj_invalidate_area(this->object_, &strip);
    }
    // beta.5 (owner decision 1A): after 10 s without input back to today.
    if (this->day_tick_ != 0 && (this->page_ != Page::Weather || now - this->day_tick_ >= 10000)) {
      this->day_tick_ = 0;
      this->day_ = 0;
      this->dirty();
    }
    if (this->weather_volume_tick_ != 0 &&
        (this->page_ != Page::Weather || now - this->weather_volume_tick_ >= weather_volume_ms)) {
      this->weather_volume_tick_ = 0;
      this->dirty();
    }
    if (this->last_rot_ != 0) {
      const auto since_rotation = now - this->last_rot_;
      if (since_rotation <= 110) this->dirty_value(this->value_, this->value_);
      if (since_rotation >= 1200) {
        this->last_rot_ = 0;
        this->dirty();
      }
    }
  }

 private:
  static constexpr Ink white{0xFFFFFF, 255};
  static constexpr Ink transparent{0, 0};
  static constexpr float pi = 3.14159265358979323846f;
  static constexpr int center = 180;
  static constexpr int text_radius = 172;
  static constexpr int touch_radius = 32;
  static constexpr int chip_height = 46;
  static constexpr int system_toggle_y = 266;
  // beta.11 (PW-UI-010): turning on the System page sets the brightness.
  static constexpr int system_brightness_y = 228;
  static constexpr int time_tabs_y = 82;
  static constexpr int time_digits_y = 168;
  static constexpr int time_button_y = 250;
  static constexpr int time_reset_x = 84;
  static constexpr int system_home_y = 318;
  static constexpr int weather_details_x = 255;
  static constexpr int weather_details_y = 292;
  static constexpr int avatar_column(size_t index) { return index % 2 == 0 ? 123 : 237; }
  static constexpr int avatar_row(size_t index) { return index < 2 ? 133 : 226; }

  lv_obj_t *object_{nullptr};
  lv_obj_t *cover_volume_{nullptr};
  int cover_volume_value_{0};
  std::array<Typography, 5> type_{};
  std::array<const lv_image_dsc_t *, 2> walls_{};
  const lv_image_dsc_t *sheen_{nullptr};
  std::array<const lv_image_dsc_t *, buddy_avatars.size()> avatars_{};
  std::array<std::array<lv_image_dsc_t, static_cast<size_t>(Icon::COUNT)>, 5> icons_{};
  Profile profile_{};
  Page page_{Page::Weather};
  Page previous_{Page::Weather};
  Page last_primary_{Page::Weather};
  std::array<Forecast, 3> forecast_{};
  std::array<int, 3> rain_hours_{-1, -1, -1};
  uint32_t weather_volume_tick_{0};
  uint32_t day_tick_{0};
  bool ha_{true};
  bool radar_direct_{false};  // beta.6: Sonos Direkt radar (weather place set)
  bool house_{false};         // 4.1.0: Home Assistant has a floor plan
  SystemInfo system_{};
  std::string place_;
  mutable int marquee_y_{-1};
  bool alarm_view_{false};
  int time_field_{-1};
  uint32_t time_field_tick_{0};
  int backlight_scale_{100};
  bool night_{false};
  mutable bool night_look_{false};
  int night_percent_{15};
  FactoryReset reset_{};  // beta.12 (PW-UI-011)
  uint32_t marquee_start_{0};
  uint32_t marquee_frame_{0};
  static constexpr uint32_t weather_volume_ms = 2500;
  std::string lamp_{"Licht"}, title_, artist_, clock_{"--:--"}, date_;
  Temperature temperature_{};
  int brightness_{0}, volume_{0}, minute_{-1}, day_{0}, focus_{0}, profile_focus_{0};
  int avatar_{0}, avatar_focus_{0};
  int timer_{60}, alarm_hour_{7}, alarm_minute_{0}, direction_{1}, previous_focus_{0};
  const lv_image_dsc_t *cover_small_{nullptr};
  const lv_image_dsc_t *cover_large_{nullptr};
  std::string cover_key_;
  // The cover at exactly the size of its disc, drawn without LVGL scaling:
  // a scaled RGB565 image goes through RGB565A8, which ESPHome compiles out
  // (LV_DRAW_SW_SUPPORT_RGB565A8 0), and showed only scattered dots
  // (progress log step 23). Box filter, once per new cover, in PSRAM.
  struct Disc {
    int side;
    uint16_t *pixels{nullptr};
    lv_image_dsc_t dsc{};
    bool ready{false};

    void build(const lv_image_dsc_t *src) {
      this->ready = false;
      if (src == nullptr || src->data == nullptr || src->header.w == 0 || src->header.h == 0 ||
          src->header.cf != LV_COLOR_FORMAT_RGB565)
        return;
      if (this->pixels == nullptr) {
        this->pixels = static_cast<uint16_t *>(heap_caps_malloc(this->side * this->side * 2, MALLOC_CAP_SPIRAM));
        if (this->pixels == nullptr) return;
      }
      const int sw = src->header.w, sh = src->header.h;
      const int stride = src->header.stride != 0 ? src->header.stride / 2 : sw;
      const auto *in = reinterpret_cast<const uint16_t *>(src->data);
      for (int y = 0; y < this->side; y++) {
        const int y0 = y * sh / this->side, y1 = std::max(y0 + 1, (y + 1) * sh / this->side);
        for (int x = 0; x < this->side; x++) {
          const int x0 = x * sw / this->side, x1 = std::max(x0 + 1, (x + 1) * sw / this->side);
          uint32_t r = 0, g = 0, b = 0, n = 0;
          for (int yy = y0; yy < y1; yy++) {
            for (int xx = x0; xx < x1; xx++) {
              const uint16_t p = in[yy * stride + xx];
              r += p >> 11;
              g += (p >> 5) & 0x3F;
              b += p & 0x1F;
              n++;
            }
          }
          this->pixels[y * this->side + x] = static_cast<uint16_t>(((r / n) << 11) | ((g / n) << 5) | (b / n));
        }
      }
      this->dsc.header.magic = LV_IMAGE_HEADER_MAGIC;
      this->dsc.header.cf = LV_COLOR_FORMAT_RGB565;
      this->dsc.header.w = this->side;
      this->dsc.header.h = this->side;
      this->dsc.header.stride = this->side * 2;
      this->dsc.data_size = this->side * this->side * 2;
      this->dsc.data = reinterpret_cast<const uint8_t *>(this->pixels);
      lv_image_cache_drop(&this->dsc);  // same address, new pixels
      this->ready = true;
    }
  };
  Disc disc_small_{64}, disc_large_{172};
  bool skip_enabled_{true};
  bool on_{false}, playing_{false}, light_ready_{false}, media_ready_{false};
  bool kelvin_selected_{false}, light_pending_{false}, media_pending_{false};
  bool running_{false}, finished_{false}, alarm_{false};
  float value_{0}, value_from_{0}, value_target_{0}, previous_value_{0};
  uint32_t transition_{0}, value_tick_{0}, last_frame_{0}, last_rot_{0}, focus_tick_{0};

  struct Draw {
    lv_layer_t *layer;
    int x;
    int y;
    uint8_t opacity;
    float scale{1.0f};
    float value{0.0f};
    Page screen{Page::Weather};
    int focus{0};
  };

  const Palette &col() const {
    return palettes[this->night_look_ ? night_palette_index(this->profile_.index) : this->profile_.index];
  }
  const Geometry &geometry() const { return geometry_for(this->profile_); }
  static const Geometry &geometry_for(const Profile &profile) { return orbit::geometry[profile.theme()]; }
  const Typography &type() const { return this->type_[this->profile_.theme()]; }
  void dirty() const { if (this->visible()) lv_obj_invalidate(this->object_); }
  // Redraws one horizontal strip (rows top..bottom of the 360 px screen).
  void dirty_strip(int top, int bottom) const {
    if (!this->visible()) return;
    lv_area_t strip;
    lv_obj_get_coords(this->object_, &strip);
    strip.y2 = strip.y1 + bottom;
    strip.y1 += top;
    lv_obj_invalidate_area(this->object_, &strip);
  }

  void dirty_value(float before, float after) const {
    if (!this->visible()) return;
    if (this->transition_ != 0) {
      this->dirty();
      return;
    }
    if (this->page_ != Page::Light && this->page_ != Page::Media && this->page_ != Page::Weather)
      return;
    lv_area_t coords;
    lv_obj_get_coords(this->object_, &coords);
    const auto invalidate = [this, &coords](int x1, int y1, int x2, int y2) {
      const lv_area_t area{coords.x1 + x1, coords.y1 + y1, coords.x1 + x2, coords.y1 + y2};
      lv_obj_invalidate_area(this->object_, &area);
    };
    const auto &geom = this->geometry();
    if (geom.motion == Motion::Fade) {
      const int first = static_cast<int>(360 * (1 - std::max(before, after)));
      const int last = static_cast<int>(360 * (1 - std::min(before, after)));
      invalidate(0, std::max(0, first - 5), 359, std::min(359, last + 5));
    } else {
      const float lo = geom.start + std::min(before, after) * (geom.end - geom.start) - 13;
      const float hi = geom.start + std::max(before, after) * (geom.end - geom.start) + 13;
      // Invalidate small boxes along the changed sweep and around both pointer
      // positions. This also covers the active scale marks and detent flash.
      const float step = std::max(8.0f, (hi - lo) / 14.0f);
      for (float angle = lo; angle <= hi + step; angle += step) {
        const auto point = polar(geom.radius, std::min(hi, angle));
        invalidate(std::max<int>(0, point.x - 26), std::max<int>(0, point.y - 26),
                   std::min<int>(359, point.x + 26), std::min<int>(359, point.y + 26));
      }
    }
  }


  // beta.5: without Home Assistant (Sonos Direkt) the HA-only pages (Radar,
  // House, Photos) are hidden; the web interface greys them out.
  // beta.6: in Sonos Direkt the radar comes from the DWD once the web
  // interface has a weather place; Photos and House still need HA.
  bool radar_shown() const { return this->ha_ || this->radar_direct_; }
  bool menu_hidden(Page page) const { return page == Page::Radar && !this->radar_shown(); }
  int menu_size() const {
    int size = 0;
    if (this->profile_.buddy()) { for (Page page : buddy_menu) size += !this->menu_hidden(page); }
    else { for (Page page : adult_menu) size += !this->menu_hidden(page); }
    return size;
  }
  Page menu_page(int index) const {
    const auto pick = [this, index](const auto &pages) {
      int i = 0;
      for (Page page : pages) {
        if (this->menu_hidden(page)) continue;
        if (i++ == index) return page;
      }
      return pages[0];
    };
    return this->profile_.buddy() ? pick(buddy_menu) : pick(adult_menu);
  }
  float menu_angle(int index) const { return -90.0f + index * 360.0f / this->menu_size(); }
  int menu_index(Page page) const {
    for (int i = 0; i < this->menu_size(); ++i)
      if (this->menu_page(i) == page) return i;
    return 0;
  }

  static lv_point_t polar(int radius, float angle) {
    const float radians = angle * pi / 180;
    return {center + static_cast<int>(roundf(radius * cosf(radians))),
            center + static_cast<int>(roundf(radius * sinf(radians)))};
  }

  static Ink mix(Ink accent, Ink base, int percent) {
    uint32_t rgb = 0;
    for (int shift : {0, 8, 16}) {
      const uint32_t a = (accent.rgb >> shift) & 255U;
      const uint32_t b = (base.rgb >> shift) & 255U;
      rgb |= ((a * percent + b * (100 - percent) + 50) / 100) << shift;
    }
    return {rgb, 255};
  }

  static lv_opa_t opacity(Draw draw, Ink color) {
    return static_cast<lv_opa_t>((draw.opacity * color.opacity + 127) / 255);
  }
  static int scaled(Draw draw, int value) {
    return static_cast<int>(roundf(value * draw.scale));
  }
  static lv_point_t point(Draw draw, int x, int y) {
    return {draw.x + center + scaled(draw, x - center),
            draw.y + center + scaled(draw, y - center)};
  }
  static lv_area_t bounds(Draw draw, int x, int y, int w, int h) {
    const auto pos = point(draw, x, y);
    return {pos.x, pos.y, pos.x + std::max(1, scaled(draw, w)) - 1,
            pos.y + std::max(1, scaled(draw, h)) - 1};
  }
  static void rect(Draw draw, int x, int y, int w, int h, int radius, Ink fill,
                   Ink border = transparent, int border_width = 0) {
    if (w <= 0 || h <= 0) return;
    lv_draw_rect_dsc_t descriptor;
    lv_draw_rect_dsc_init(&descriptor);
    descriptor.radius = radius == LV_RADIUS_CIRCLE ? radius : scaled(draw, radius);
    descriptor.bg_color = lv_color_hex(fill.rgb);
    descriptor.bg_opa = opacity(draw, fill);
    descriptor.border_color = lv_color_hex(border.rgb);
    descriptor.border_opa = opacity(draw, border);
    descriptor.border_width = border_width;
    const auto area = bounds(draw, x, y, w, h);
    lv_draw_rect(draw.layer, &descriptor, &area);
  }
  static void circle(Draw draw, int x, int y, int radius, Ink fill,
                     Ink border = transparent, int border_width = 0) {
    rect(draw, x - radius, y - radius, 2 * radius, 2 * radius, LV_RADIUS_CIRCLE,
         fill, border, border_width);
  }
  static void arc(Draw draw, int x, int y, int radius, float start, float end,
                  int width, Ink color, bool rounded = false) {
    if (end <= start) return;
    lv_draw_arc_dsc_t descriptor;
    lv_draw_arc_dsc_init(&descriptor);
    descriptor.center = point(draw, x, y);
    descriptor.radius = scaled(draw, radius + width / 2);
    descriptor.start_angle = start;
    descriptor.end_angle = end;
    descriptor.width = std::max(1, scaled(draw, width));
    descriptor.color = lv_color_hex(color.rgb);
    descriptor.opa = opacity(draw, color);
    descriptor.rounded = rounded;
    if (descriptor.start_angle != descriptor.end_angle) lv_draw_arc(draw.layer, &descriptor);
  }
  static void line(Draw draw, lv_point_t a, lv_point_t b, int width, Ink color, int dash = 0) {
    lv_draw_line_dsc_t descriptor;
    lv_draw_line_dsc_init(&descriptor);
    const auto p1 = point(draw, a.x, a.y);
    const auto p2 = point(draw, b.x, b.y);
    descriptor.p1 = {p1.x, p1.y};
    descriptor.p2 = {p2.x, p2.y};
    descriptor.width = width;
    descriptor.color = lv_color_hex(color.rgb);
    descriptor.opa = opacity(draw, color);
    descriptor.dash_width = dash;
    descriptor.dash_gap = dash;
    lv_draw_line(draw.layer, &descriptor);
  }
  static void tick_mark(Draw draw, int from, int to, float angle, int width, Ink color) {
    line(draw, polar(from, angle), polar(to, angle), width, color);
  }

  static void image(Draw draw, const lv_image_dsc_t *src, int x, int y, int size, Ink ink = white) {
    lv_draw_image_dsc_t descriptor;
    lv_draw_image_dsc_init(&descriptor);
    descriptor.src = src;
    descriptor.recolor = lv_color_hex(ink.rgb);
    descriptor.recolor_opa = src->header.cf == LV_COLOR_FORMAT_A8 ? LV_OPA_COVER : LV_OPA_TRANSP;
    descriptor.opa = opacity(draw, ink);
    descriptor.scale_x = descriptor.scale_y = scaled(draw, size) * LV_SCALE_NONE / src->header.w;
    descriptor.antialias = true;
    const auto pos = point(draw, x - size / 2, y - size / 2);
    const lv_area_t area{pos.x, pos.y, pos.x + src->header.w - 1, pos.y + src->header.h - 1};
    lv_draw_image(draw.layer, &descriptor, &area);
  }
  // Round cover disc with a hairline ring, from the matching pre-sized disc
  // image. Unscaled also during the short scale transition (0.92-1.0).
  void cover_disc(Draw draw, int x, int y, int size) const {
    const Disc &disc = size > this->disc_small_.side ? this->disc_large_ : this->disc_small_;
    if (!disc.ready) return;
    lv_draw_image_dsc_t descriptor;
    lv_draw_image_dsc_init(&descriptor);
    descriptor.src = &disc.dsc;
    descriptor.opa = opacity(draw, white);
    descriptor.clip_radius = LV_RADIUS_CIRCLE;
    const auto mid = point(draw, x, y);
    const lv_area_t area{mid.x - disc.side / 2, mid.y - disc.side / 2, mid.x - disc.side / 2 + disc.side - 1,
                         mid.y - disc.side / 2 + disc.side - 1};
    descriptor.image_area = area;
    lv_draw_image(draw.layer, &descriptor, &area);
    circle(draw, x, y, size / 2, transparent, this->col().line, 1);
  }
  void icon(Draw draw, Icon icon, int x, int y, int size, Ink ink) const {
    image(draw, &this->icons_[this->profile_.theme()][static_cast<size_t>(icon)], x, y, size, ink);
  }

  int letter_space(const lv_font_t *font) const {
    if (this->profile_.theme() != 1) return 0;
    return font == this->type().label || font == this->type().caption || font == this->type().title ? 1 : 0;
  }
  static int text_width(const char *value, const lv_font_t *font, int spacing = 0) {
    lv_point_t size{};
    lv_text_get_size(&size, value, font, spacing, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
    return size.x;
  }

  void text(Draw draw, const char *value, int x, int y, const lv_font_t *font,
            Ink ink, int max_width = 298, bool left = false, int cap_height = 0) const {
    if (value == nullptr || *value == '\0') return;
    const int top = cap_height == 0 ? y - font->line_height / 2
        : y - (font->line_height - font->base_line) + cap_height / 2;
    const int vertical = std::max(std::abs(top - center),
                                  std::abs(top + static_cast<int>(font->line_height) - 1 - center));
    if (vertical >= text_radius) return;
    const int chord = static_cast<int>(std::sqrt(static_cast<float>(text_radius * text_radius - vertical * vertical)));
    if (left && x < center - chord) return;
    max_width = std::min(max_width, left ? center + chord - x : 2 * (chord - std::abs(x - center)));
    if (max_width <= 0) return;

    char buffer[160];
    size_t length = std::min(strlen(value), sizeof(buffer) - sizeof("…"));
    while (length > 0 && (static_cast<uint8_t>(value[length]) & 0xC0) == 0x80) --length;
    memcpy(buffer, value, length);
    buffer[length] = 0;
    if (this->profile_.theme() == 1) {
      for (size_t i = 0; i < length; ++i) {
        auto &character = buffer[i];
        if (character >= 'a' && character <= 'z') character -= 'a' - 'A';
        if (static_cast<uint8_t>(character) == 0xC3 && i + 1 < length) {
          auto &suffix = buffer[++i];
          const auto byte = static_cast<uint8_t>(suffix);
          if (byte == 0xA4 || byte == 0xB6 || byte == 0xBC) suffix -= 0x20;
        }
      }
    }
    const int spacing = this->letter_space(font);
    int width = text_width(buffer, font, spacing);
    if (value[length] != 0 || width > max_width) {
      for (;;) {
        memcpy(buffer + length, "…", sizeof("…"));
        width = text_width(buffer, font, spacing);
        if (width <= max_width) break;
        if (length == 0) return;
        do { --length; }
        while (length > 0 && (static_cast<uint8_t>(buffer[length]) & 0xC0) == 0x80);
      }
    }
    lv_draw_label_dsc_t descriptor;
    lv_draw_label_dsc_init(&descriptor);
    descriptor.text = buffer;
    descriptor.text_local = true;
    descriptor.font = font;
    descriptor.color = lv_color_hex(ink.rgb);
    descriptor.opa = opacity(draw, ink);
    descriptor.letter_space = spacing;
    const auto pos = point(draw, x, top);
    const int left_edge = left ? pos.x : pos.x - width / 2;
    const lv_area_t area{left_edge, pos.y, left_edge + width + 1, pos.y + font->line_height - 1};
    lv_draw_label(draw.layer, &descriptor, &area);
  }

  void title(Draw draw, Icon symbol, const char *label, int y = 92) const {
    const auto *font = this->type().label;
    const int width = std::min(205, text_width(label, font, this->letter_space(font)));
    const int x = center - (32 + width) / 2;
    this->icon(draw, symbol, x + 12, y, 24, this->col().fg2);
    this->text(draw, label, x + 32, y, font, this->col().fg2, 205, true);
  }

  void hero(Draw draw, const char *value, const char *unit, Ink color, int y = 186) const {
    const auto &type = this->type();
    const int number = text_width(value, type.hero);
    const bool degrees = unit[0] && unit[0] != '%' && unit[0] != 'K';
    const int gap = degrees ? 2 : 5;
    const int unit_width = *unit ? gap + text_width(unit, type.unit) : 0;
    const int x = center - (number + unit_width) / 2;
    const int hero_cap = type.hero_size * type.cap_percent / 100;
    const int unit_cap = type.unit_size * type.cap_percent / 100;
    this->text(draw, value, x, y, type.hero, color, 330, true, hero_cap);
    if (unit_width > 0)
      this->text(draw, unit, x + number + gap,
                 y + (degrees ? -1 : 1) * (hero_cap - unit_cap) / 2,
                 type.unit, this->col().fg2, 70, true, unit_cap);
  }

  void plate(Draw draw, int x, int y, int w, int h, bool active, bool enabled,
             bool circular = false) const {
    const auto &color = this->col();
    const int theme = this->profile_.theme();
    const int radius = circular ? LV_RADIUS_CIRCLE : theme == 2 ? 4 : theme == 1 ? 9 : h / 2;
    const Ink fill = !enabled || (!active && theme == 2) ? transparent : active ? color.accent : color.surface;
    const Ink outline = !enabled ? color.fg3 : active ? transparent : color.line;
    rect(draw, x - w / 2, y - h / 2, w, h, radius, fill, outline, 1 + (theme == 4));
  }

  void button(Draw draw, int x, int y, int radius, Icon symbol, int size,
              bool active = false, bool enabled = true) const {
    const auto &color = this->col();
    this->plate(draw, x, y, radius * 2, radius * 2, active, enabled, true);
    this->icon(draw, symbol, x, y, size, !enabled ? color.fg3 : active ? color.onAccent : color.fg1);
  }

  void background(Draw draw, bool lens = false, int lens_radius = 96, int lens_y = 176) const {
    const auto &color = this->col();
    if (this->profile_.theme() == 0) {
      image(draw, this->walls_[this->profile_.day() && !this->night_look_], center, center, 360);
      if (lens) {
        circle(draw, center, lens_y, lens_radius, color.surface, color.line, 1);
        image(draw, this->sheen_, center, lens_y, lens_radius * 2, color.sheen);
      }
    } else {
      rect(draw, 0, 0, 360, 360, 0, color.bg);
      if (this->profile_.theme() == 1) circle(draw, center, center, 178, transparent, color.line, 1);
    }
  }

  float target_value() const {
    if (this->page_ == Page::Light) {
      if (this->kelvin_selected_ && this->temperature_.supported())
        return std::clamp((this->temperature_.current - this->temperature_.minimum) /
            static_cast<float>(this->temperature_.maximum - this->temperature_.minimum), 0.0f, 1.0f);
      return this->on_ ? this->brightness_ / 100.0f : 0;
    }
    if (this->page_ == Page::Media) return this->volume_ / 100.0f;
    if (this->page_ == Page::Weather) return this->weather_volume_tick_ != 0 ? this->volume_ / 100.0f : 0;
    return 0;
  }

  void indicator(Draw draw, Ink domain, bool available, bool on, bool pending) const {
    const auto &color = this->col();
    const auto &geom = this->geometry();
    const float value = std::clamp(draw.value, 0.0f, 1.0f);
    const float angle = geom.start + (geom.end - geom.start) * value;
    const auto point = polar(geom.radius, angle);
    const bool adjusting = this->last_rot_ != 0;
    const int flash = adjusting && lv_tick_elaps(this->last_rot_) < 80 ? 2 : 0;
    const int theme = this->profile_.theme();
    if (theme == 3) {
      if (!available) line(draw, {0, 300}, {359, 300}, 2, color.fg3, 5);
      if (available && on) {
        const int edge = static_cast<int>(roundf(360 * (1 - value)));
        rect(draw, 0, edge, 360, 360 - edge, 0, mix(domain, color.bg, color.fill_mix));
        line(draw, {0, edge}, {359, edge}, (adjusting ? 4 : 2) + flash, domain, pending ? 6 : 0);
      }
      return;
    }
    if (theme == 1) {
      const int lit = available ? std::clamp(static_cast<int>(roundf(value * geom.segments)), 0, geom.segments) : 0;
      const float step = (geom.end - geom.start) / static_cast<float>(geom.segments);
      for (int i = 0; i < geom.segments; ++i) {
        const bool head = i == lit - 1;
        const Ink ink = i >= lit ? color.track : !on ? color.fg3 : head ? (pending ? color.fg2 : color.fg1) : domain;
        arc(draw, center, center, geom.radius, geom.start + i * step,
            geom.start + (i + 1) * step - 1.6f, geom.width + (head ? flash : 0), ink);
      }
      return;
    }
    if (theme == 2 && !available) {
      for (int a = geom.start; a < geom.end; a += 4)
        arc(draw, center, center, geom.radius, a, a + 1, geom.width, color.track);
    } else {
      arc(draw, center, center, geom.radius, geom.start, geom.end, geom.width, color.track, theme != 2);
    }
    if (theme == 2) {
      for (int i = 0; i <= 30; ++i) {
        const float fraction = i / 30.0f;
        const bool major = i % 5 == 0;
        const bool active = available && on && fraction <= value;
        const bool highlight = active && flash > 0 && fabsf(fraction - value) < 0.017f;
        tick_mark(draw, geom.radius + 8, geom.radius + (major ? 20 : 14) + (highlight ? 3 : 0),
                  geom.start + (geom.end - geom.start) * fraction, major ? 2 : 1,
                  highlight ? color.accent : active ? color.fg2 : color.fg3);
      }
    }
    if (!available) return;
    if (on || theme != 4)
      arc(draw, center, center, geom.radius, geom.start, angle, geom.width, on ? domain : color.fg3, theme != 2);
    if (!on && theme != 4) return;
    if (theme == 2) {
      circle(draw, point.x, point.y, adjusting ? 9 : 8, pending ? color.bg : color.accent, color.accent, 2);
    } else if (theme == 0) {
      const int radius = 11 + (adjusting ? 2 : 0) + flash;
      circle(draw, point.x, point.y + 2, radius + 1, {0, 71});
      circle(draw, point.x, point.y, radius, pending ? color.bg : white, domain, pending ? 2 : 0);
      if (!pending) circle(draw, point.x, point.y, radius * 4 / 10, domain);
    } else {
      const int radius = 19 + (adjusting ? 2 : 0) + flash;
      circle(draw, point.x, point.y, radius, this->profile_.day() ? white : color.fg1,
             pending ? color.accent : domain, 4);
      const Ink face = this->profile_.day() ? color.fg1 : color.bg;
      const bool sleepy = !on || value < .34f;
      for (int x : {point.x - 6, point.x + 6}) {
        if (sleepy) line(draw, {x - 3, point.y - 3}, {x + 3, point.y - 3}, 2, face);
        else circle(draw, x, point.y - 3, 2, face);
      }
      const int smile = sleepy ? 22 : value < .67f ? 46 : 70;
      arc(draw, point.x, point.y + 1, 7, 90 - smile, 90 + smile, 2, face, true);
    }
  }

  void dots(Draw draw, int count, int active, int y = 296) const {
    const auto &color = this->col();
    const int theme = this->profile_.theme();
    const int gap = theme == 1 ? 18 : 14;
    for (int i = 0; i < count; ++i) {
      const int x = center + (2 * i - count + 1) * gap / 2;
      if (theme == 1) rect(draw, x - 6, y - 1, 12, 3, 0, i == active ? color.accent : color.fg3);
      else if (theme == 2) {
        const int size = i == active ? 7 : 4;
        rect(draw, x - size / 2, y - size / 2, size, size, 0, i == active ? color.accent : color.fg3);
      } else circle(draw, x, y, i == active ? 4 : 3, i == active ? color.fg1 : color.fg3);
    }
  }

  void domain_dots(Draw draw) const {
    const int theme = this->profile_.theme();
    const auto &color = this->col();
    const auto render = [&](const auto &pages) {
      for (size_t i = 0; i < pages.size(); ++i) {
        const bool active = pages[i] == draw.screen;
        const float angle = -90.0f + (static_cast<float>(i) - (pages.size() - 1) / 2.0f) * 5.5f;
        const Ink ink = active ? color.fg1 : color.fg3;
        if (theme == 1 || theme == 2) tick_mark(draw, 167, 174, angle, active ? 3 : 2, ink);
        else {
          const auto pos = polar(170, angle);
          circle(draw, pos.x, pos.y, active ? 4 : 2, ink);
        }
      }
    };
    if (this->profile_.buddy()) render(buddy_swipe);
    else render(adult_swipe);
  }

  void light_screen(Draw draw) const {
    const auto &color = this->col();
    this->background(draw, true);
    const bool temperature = this->kelvin_selected_ && this->temperature_.supported();
    const Ink domain = temperature ? mix(color.light, color.cool, static_cast<int>(this->target_value() * 100)) : color.light;
    this->indicator(draw, domain, this->light_ready_, this->on_, this->light_pending_);
    this->domain_dots(draw);
    this->title(draw, this->light_ready_ ? Icon::BULB : Icon::ALERT, this->lamp_.c_str());
    char number[16];
    snprintf(number, sizeof(number), "%d", temperature ? this->temperature_.current : this->brightness_);
    this->hero(draw, !this->light_ready_ ? "—" : !this->on_ ? "Aus" : number,
               this->light_ready_ && this->on_ ? (temperature ? "K" : "%") : "",
               !this->light_ready_ ? color.fg3 : this->on_ ? color.fg1 : color.fg2);
    this->plate(draw, center, 296, 136, chip_height, false, this->light_ready_);
    const int selected_x = temperature ? 213 : 147;
    if (this->profile_.theme() == 0) {
      rect(draw, selected_x - 29, 277, 58, 38, 19, color.surfaceHi);
    } else {
      this->plate(draw, selected_x, 296, 58, 38, true, this->light_ready_);
    }
    const Ink selected = this->profile_.theme() == 0 ? color.fg1 : color.onAccent;
    this->icon(draw, Icon::SUN, 147, 296, 24, temperature ? color.fg2 : selected);
    this->icon(draw, Icon::KELVIN, 213, 296, 24, !this->temperature_.supported() ? color.fg3 :
        temperature ? selected : color.fg2);
    if (!this->profile_.buddy()) this->button(draw, 274, 258, 23, Icon::LEAF, 22);
  }

  int media_controls_y() const { return this->profile_.buddy() ? 282 : 267; }

  void media_screen(Draw draw) const {
    const auto &color = this->col();
    const bool adjusting = this->last_rot_ != 0;
    this->background(draw);
    this->indicator(draw, color.media, this->media_ready_, true, this->media_pending_);
    this->domain_dots(draw);
    const auto *caption = this->type().caption;
    char volume[12];
    snprintf(volume, sizeof(volume), "%d", this->volume_);
    if (adjusting) {
      this->title(draw, Icon::VOL, "Lautstärke");
      this->hero(draw, volume, "", color.fg1);
    } else {
      const char *title = !this->media_ready_ ? "Nicht verfügbar" :
          this->title_.empty() ? "Keine Wiedergabe" : this->title_.c_str();
      if (this->media_ready_ && !this->title_.empty()) this->cover_disc(draw, center, 58, 64);
      this->text(draw, title, center, 112, this->type().title,
                 this->media_ready_ ? color.fg1 : color.fg3, 248);
      this->text(draw, this->artist_.c_str(), center, 146, caption, color.fg2, 200);
      const bool transport = this->media_ready_ && this->profile_.permits_transport(this->volume_);
      this->button(draw, 92, 212, touch_radius, Icon::PREV, 24, false, transport && this->skip_enabled_);
      this->button(draw, 180, 212, 42, this->playing_ ? Icon::PAUSE : Icon::PLAY, 34, true,
                   transport || (this->media_ready_ && this->playing_));
      this->button(draw, 268, 212, touch_radius, Icon::NEXT, 24, false, transport && this->skip_enabled_);
    }
    const int controls_y = this->media_controls_y();
    this->plate(draw, 124, controls_y, 80, 40, false, this->media_ready_);
    this->text(draw, "Medien", 124, controls_y, caption,
               this->media_ready_ ? color.fg1 : color.fg3, 78);
    this->icon(draw, Icon::VOL, 181, controls_y, 20, color.fg2);
    this->text(draw, this->media_ready_ ? volume : "—", 206, controls_y, caption, color.fg2);
    this->button(draw, 255, controls_y, 23, Icon::PLUG, 22);
  }

  Ink temperature_colour(int temperature) const {
    const auto &color = this->col();
    return temperature < 8 ? color.cool : temperature < 20 ? color.light : color.heat;
  }

  void weather_row(Draw draw, const Forecast &weather, int y) const {
    const auto &color = this->col();
    const auto *font = this->type().caption;
    const auto number = [this, draw, y, font, &color](Icon icon, int x, int value, bool rain = false) {
      char buffer[16] = "—";
      if (rain && value >= 0) format_rain(buffer, sizeof(buffer), value);
      else if (!rain && value > -100) snprintf(buffer, sizeof(buffer), "%d°", value);
      const int width = text_width(buffer, font, this->letter_space(font));
      const int start = x - (22 + width) / 2;
      this->icon(draw, icon, start + 9, y, 18, color.fg2);
      this->text(draw, buffer, start + 22, y, font, color.fg1, 74, true);
    };
    number(Icon::UP, 107, weather.high);
    number(Icon::DOWN, 180, weather.low);
    number(Icon::DROP, 255, weather.rain, true);
  }

  // Tenths of mm as "0,4 mm" / "12 mm" (German decimal comma).
  static void format_rain(char *buffer, size_t size, int tenths) {
    if (tenths >= 100) snprintf(buffer, size, "%d mm", (tenths + 5) / 10);
    else snprintf(buffer, size, "%d,%d mm", tenths / 10, tenths % 10);
  }

  // beta.5 weather arcs. Left: the day's range from minimum (bottom) to
  // maximum (top), the current temperature as a red dot (today only).
  // Right: rain of the next three hours, one segment per hour, full at
  // 4 mm/h, with the sum as a caption.
  void weather_arcs(Draw draw, const Forecast &weather, bool today) const {
    const auto &color = this->col();
    const int radius = 160, width = 8;
    constexpr float left_start = 140, left_end = 240, right_start = 300, right_end = 400;
    if (weather.low > -100 && weather.high > -100) {
      // Cool to warm along the arc: low colour at the bottom, high at the top.
      const float mid = (left_start + left_end) / 2;
      arc(draw, center, center, radius, left_start, mid, width, this->temperature_colour(weather.low), true);
      arc(draw, center, center, radius, mid, left_end, width, this->temperature_colour(weather.high), true);
      char value[8];
      // 4.1.0 (PW-UI-016): both lower labels stay clear of the row below,
      // in Buddy the left one also of the figure.
      const int low_angle = this->profile_.buddy() ? 13 : 20;
      const auto low_at = polar(radius - 26, left_start + low_angle), high_at = polar(radius - 26, left_end - 4);
      snprintf(value, sizeof(value), "%d°", weather.low);
      this->text(draw, value, low_at.x, low_at.y, this->type().caption, color.fg2, 48);
      snprintf(value, sizeof(value), "%d°", weather.high);
      this->text(draw, value, high_at.x, high_at.y, this->type().caption, color.fg2, 48);
      if (today && weather.temperature > -100) {
        const int span = std::max(1, weather.high - weather.low);
        const float fraction = std::clamp((weather.temperature - weather.low) / static_cast<float>(span), 0.0f, 1.0f);
        // LVGL angles grow clockwise: the minimum sits at the bottom (240°
        // is the top end of the left arc, 140° its bottom end).
        const auto dot = polar(radius + width / 2, left_start + (left_end - left_start) * fraction);
        circle(draw, dot.x, dot.y, 9, {0xE5484D, 255}, white, 2);
      }
    } else {
      arc(draw, center, center, radius, left_start, left_end, width, color.track, true);
    }
    const float step = (right_end - right_start) / 3.0f;
    int total = 0;
    bool known = false;
    for (int i = 0; i < 3; ++i) {
      const int value = today ? this->rain_hours_[i] : -1;
      const float from = right_start + i * step + 1.5f, to = right_start + (i + 1) * step - 1.5f;
      arc(draw, center, center, radius, from, to, width, color.track, true);
      if (value < 0) continue;
      known = true;
      total += value;
      const float fill = std::clamp(value / 40.0f, 0.0f, 1.0f);
      if (fill > 0) arc(draw, center, center, radius, from, from + (to - from) * std::max(fill, 0.12f), width, color.cool, true);
    }
    char caption[16] = "—";
    if (known) format_rain(caption, sizeof(caption), total);
    const auto at = polar(radius - 42, (right_start + right_end) / 2);
    if (today) this->icon(draw, Icon::DROP, at.x, at.y - 12, 16, color.fg2);
    this->text(draw, today ? caption : "", at.x, at.y + 10, this->type().caption, color.fg2, 74);
    if (today) {
      // beta.5: where "now" is. The rain arc runs clockwise from now (top)
      // through the next three hours; a white tick marks its start.
      tick_mark(draw, radius - width / 2 - 5, radius + width / 2 + 3, right_start, 3, white);
      const auto now_at = polar(radius - 24, right_start + 7);
      this->text(draw, "jetzt", now_at.x, now_at.y, this->type().caption, color.fg1, 56);
      const auto end_at = polar(radius - 24, right_end - 20);
      this->text(draw, "+3 h", end_at.x, end_at.y, this->type().caption, color.fg3, 48);
    }
  }

  void weather_screen(Draw draw) const {
    const auto &color = this->col();
    const auto &weather = this->forecast_[this->day_];
    const bool available = weather.temperature > -100;
    const char *days[] = {"Jetzt", "Morgen", "Übermorgen"};
    this->background(draw, true);
    if (this->weather_volume_tick_ != 0)
      this->indicator(draw, color.media, this->media_ready_, true, this->media_pending_);
    else
      this->weather_arcs(draw, weather, this->day_ == 0);
    if (!this->place_.empty())
      this->text(draw, this->place_.c_str(), center, 50, this->type().caption, color.fg3, 150);
    this->domain_dots(draw);
    char buffer[12];
    snprintf(buffer, sizeof(buffer), "%d°", weather.temperature);
    if (this->profile_.buddy()) {
      rect(draw, 63, 94, 103, 145, 30, color.surfaceHi, color.line, 1);
      image(draw, this->avatars_[this->avatar_], 114, 153, 114);
      this->text(draw, "Avatar", 114, 218, this->type().caption, color.fg1, 84);
      this->icon(draw, weather.icon, 224, 120, 45, available ? color.fg1 : color.fg3);
      this->text(draw, available ? buffer : "—", 224, 173, this->type().title,
                 available ? color.fg1 : color.fg3, 109);
      this->text(draw, days[this->day_], 224, 211, this->type().caption, color.fg2, 128);
      if (available) this->weather_row(draw, weather, 260);
      this->dots(draw, 3, this->day_, 298);
      this->button(draw, weather_details_x, weather_details_y, 22, Icon::CLOUD, 21);
      return;
    }
    this->title(draw, weather.icon, days[this->day_]);
    snprintf(buffer, sizeof(buffer), "%d", weather.temperature);
    this->hero(draw, available ? buffer : "—", available ? "°" : "",
               available ? color.fg1 : color.fg3, 186);
    if (available) this->weather_row(draw, weather, 246);
    this->dots(draw, 3, this->day_);
    this->button(draw, weather_details_x, weather_details_y, 22, Icon::CLOUD, 21);
  }

  void avatar_screen(Draw draw) const {
    const auto &color = this->col();
    this->background(draw, true);
    this->text(draw, "Dein Avatar", center, 62, this->type().title, color.fg1, 225);
    for (size_t i = 0; i < this->avatars_.size(); ++i) {
      const int x = avatar_column(i), y = avatar_row(i);
      const bool focused = static_cast<int>(i) == this->avatar_focus_;
      rect(draw, x - 47, y - 41, 94, 82, 25, color.surfaceHi,
           focused ? color.accent : color.line, focused ? 2 : 1);
      image(draw, this->avatars_[i], x, y, 76);
      if (static_cast<int>(i) == this->avatar_)
        circle(draw, x + 31, y - 23, 5, color.accent);
    }
    this->plate(draw, center, 304, 98, 42, false, true);
    this->text(draw, "Zurück", center, 304, this->type().caption, color.fg1, 88);
  }

  void standby_screen(Draw draw) const {
    const auto &color = this->col();
    const auto &type = this->type();
    const auto &weather = this->forecast_[0];
    const int theme = this->profile_.theme();
    const bool day = this->profile_.day();
    this->background(draw);
    if (theme == 0) circle(draw, center, center, 150, transparent, color.line, 1);
    if (theme == 1 || theme == 2) {
      for (int i = 0; i < 60; ++i) {
        const float angle = -90 + i * 6;
        const Ink ink = i == this->minute_ ? color.accent :
            i < this->minute_ ? (theme == 1 ? color.fg3 : color.fg2) :
            theme == 1 ? color.track : color.fg3;
        if (theme == 1) arc(draw, center, center, 170, angle + 1, angle + 5, 4, ink);
        else tick_mark(draw, 158, i % 5 == 0 ? 170 : 165, angle, i == this->minute_ ? 3 : 1, ink);
      }
    }
    // beta.5 (owner decision 3A): one cover screensaver in both modes, the
    // full-screen cover. The Orbit cover disc is gone; without playback the
    // standby shows the clock and weather.
    if (theme == 3)
      rect(draw, 0, 296, 360, 64, 0, mix(this->temperature_colour(weather.temperature), color.bg, color.fill_mix * 55 / 100));
    const int cap = type.hero_size * type.cap_percent / 100;
    if (theme == 4) {
      this->icon(draw, day ? weather.icon : Icon::MOON, center, day ? 94 : 98,
                 day ? 64 : 44, day ? color.fg1 : color.fg2);
      this->text(draw, this->clock_.c_str(), center, day ? 190 : 186, type.hero,
                 color.fg1, 345, false, cap);
      if (day) { this->weather_row(draw, weather, 264); return; }
    } else {
      this->text(draw, this->clock_.c_str(), center, day ? 158 : 168, type.hero,
                 color.fg1, 345, false, cap);
      if (day) this->text(draw, this->date_.c_str(), center, 216, type.caption, color.fg2);
    }
    char value[22] = "—";
    if (weather.temperature > -100) snprintf(value, sizeof(value), "%d°", weather.temperature);
    const int y = day || theme == 4 ? 262 : 242;
    this->icon(draw, weather.icon, day ? 107 : 158, y, day ? 34 : 20, day ? color.fg1 : color.fg3);
    this->text(draw, value, day ? 142 : 187, y, day ? type.title : type.caption, day ? color.fg1 : color.fg3);
    if (day) {
      snprintf(value, sizeof(value), "%d° / %d°", weather.high, weather.low);
      this->text(draw, weather.high > -100 && weather.low > -100 ? value : "—",
                 222, y, type.caption, color.fg2);
    }
  }

  static Icon menu_icon(Page page) {
    constexpr Icon icons[] = {Icon::CLOUDSUN, Icon::BULB, Icon::PLAY, Icon::SUN,
                             Icon::HOME, Icon::RAIN, Icon::MOON};
    return icons[static_cast<int>(page)];
  }
  const char *menu_label(Page page) const {
    constexpr const char *labels[] = {"Wetter", "Licht", "Medien", "Zeit", "Mehr", "Radar", "Standby"};
    return this->profile_.buddy() && page == Page::Media ? "Musik" : labels[static_cast<int>(page)];
  }
  Ink menu_colour(Page page) const {
    const auto &color = this->col();
    const Ink colours[] = {color.cool, color.light, color.media, color.heat,
                           color.solar, color.shutter, color.accent};
    return colours[static_cast<int>(page)];
  }

  void menu_status(Page page, char (&status)[30]) const {
    switch (page) {
      case Page::Light:
        if (!this->light_ready_) snprintf(status, sizeof(status), "—");
        else if (this->on_) snprintf(status, sizeof(status), "%d%%", this->brightness_);
        else snprintf(status, sizeof(status), "Aus");
        break;
      case Page::Media:
        snprintf(status, sizeof(status), "%s", this->playing_ ? "Läuft" : "Pausiert");
        break;
      case Page::Weather:
        if (this->forecast_[0].temperature > -100)
          snprintf(status, sizeof(status), "%d°", this->forecast_[0].temperature);
        break;
      case Page::Time:
        snprintf(status, sizeof(status), "%02d:%02d", this->timer_ / 60, this->timer_ % 60);
        break;
      case Page::Standby:
        snprintf(status, sizeof(status), "%s", this->clock_.c_str());
        break;
      default: break;
    }
  }

  void menu(Draw draw) const {
    const auto &color = this->col();
    const auto &type = this->type();
    const auto page = this->menu_page(draw.focus);
    const float focus_progress = this->focus_tick_ == 0 ? 1 :
        std::min(1.0f, lv_tick_elaps(this->focus_tick_) / static_cast<float>(this->geometry().value_ms));
    const float focus = draw.focus == this->focus_
        ? this->previous_focus_ + (draw.focus - this->previous_focus_) * focus_progress : draw.focus;
    const int theme = this->profile_.theme();
    char status[30]{};
    this->menu_status(page, status);
    this->background(draw, theme == 0, 72, 180);
    if (theme == 3) {
      rect(draw, 0, 0, 360, 360, 0, mix(this->menu_colour(page), color.bg, color.fill_mix + 10));
      this->icon(draw, menu_icon(page), center, 138, 76, color.fg1);
      this->text(draw, this->menu_label(page), center, 222, type.title, color.fg1);
      this->text(draw, status, center, 258, type.caption, color.fg2);
      this->dots(draw, this->menu_size(), draw.focus, 302);
      return;
    }
    if (theme == 1) {
      this->plate(draw, center, center, 272, 72, false, true);
      rect(draw, 44, 152, 4, 56, 0, color.accent);
      const float active = -28 + 56.0f * focus / (this->menu_size() - 1);
      arc(draw, center, center, 169, -28, 28, 3, color.track);
      arc(draw, center, center, 169, active - 4, active + 4, 5, color.accent);
      for (int i = std::max(0, draw.focus - 1); i < std::min(this->menu_size(), draw.focus + 2); ++i) {
        const float distance = i - focus;
        const int y = static_cast<int>(180 + distance * 74);
        const bool active_row = i == draw.focus;
        const auto row = this->menu_page(i);
        const Ink ink = active_row ? color.fg1 : fabsf(distance) < 1.5f ? color.fg2 : color.fg3;
        this->icon(draw, menu_icon(row), 86, y, 30 - static_cast<int>(std::min(2.0f, fabsf(distance)) * 6), active_row ? color.accent : ink);
        this->text(draw, this->menu_label(row), 116, active_row ? y - 11 : y,
                   active_row ? type.title : type.label, ink, 180, true);
      }
      this->text(draw, status, 116, 199, type.caption, color.fg2, 180, true);
      return;
    }
    if (theme == 2) {
      for (int i = 0; i < 60; ++i)
        tick_mark(draw, 166, i % 10 == 0 ? 172 : 169, i * 6, 1, color.fg3);
      const float angle = -90.0f + focus * 360.0f / this->menu_size();
      arc(draw, center, center, 159, angle - 18, angle + 18, 4, color.accent);
    }
    for (int i = 0; i < this->menu_size(); ++i) {
      const auto item = this->menu_page(i);
      const bool focused = i == draw.focus;
      const auto pos = polar(theme == 4 ? 116 : 122, this->menu_angle(i));
      if (theme == 4) {
        circle(draw, pos.x, pos.y, focused ? 40 : 30,
               focused ? this->menu_colour(item) : color.surface, color.line, focused ? 0 : 2);
      } else if (theme == 0) {
        circle(draw, pos.x, pos.y, focused ? 36 : 28,
               focused ? color.surfaceHi : color.surface, focused ? color.accent : color.line, focused ? 2 : 1);
      } else if (focused) {
        rect(draw, pos.x - 29, pos.y - 29, 58, 58, 4, transparent, color.accent, 2);
      }
      const Ink ink = theme == 4 && focused ? (this->profile_.day() ? white : color.bg) :
          focused ? color.fg1 : color.fg2;
      const int size = theme == 4 ? (focused ? 34 : 26) : theme == 2 || focused ? 28 : 22;
      this->icon(draw, menu_icon(item), pos.x, pos.y, size, ink);
    }
    this->text(draw, this->menu_label(page), center, theme == 4 ? 180 : 170, type.title, color.fg1, 156);
    if (theme != 4) this->text(draw, status, center, 204, type.caption, color.fg2, 156);
  }

  void time_screen(Draw draw) const {
    const auto &color = this->col();
    const auto &type = this->type();
    this->background(draw, true);
    this->domain_dots(draw);
    // Tabs: Timer | Wecker, the active one filled.
    const struct { int x; const char *label; bool alarm; } tabs[]{{128, "Timer", false}, {232, "Wecker", true}};
    for (const auto &tab : tabs) {
      const bool on = tab.alarm == this->alarm_view_;
      this->plate(draw, tab.x, time_tabs_y, 100, 40, on, true);
      this->text(draw, tab.label, tab.x, time_tabs_y, type.caption, on ? color.onAccent : color.fg1, 92);
    }
    int first, second;
    if (this->alarm_view_) {
      first = this->alarm_hour_;
      second = this->alarm_minute_;
    } else {
      first = std::clamp(this->timer_, 0, 5999) / 60;
      second = std::clamp(this->timer_, 0, 5999) % 60;
    }
    // Digits: two fields around the colon; the chosen one in the accent with
    // a bar below it.
    char left[4], right[4];
    snprintf(left, sizeof(left), "%02d", first);
    snprintf(right, sizeof(right), "%02d", second);
    const int digits = text_width("00", type.hero), colon = text_width(":", type.hero);
    const int gap = 6, x0 = center - (2 * digits + colon + 2 * gap) / 2;
    const int cap = type.hero_size * type.cap_percent / 100;
    const int field = this->time_field_;
    const Ink idle = color.fg1;
    this->text(draw, left, x0, time_digits_y, type.hero, field == 0 ? color.accent : idle, 200, true, cap);
    this->text(draw, ":", x0 + digits + gap, time_digits_y, type.hero, color.fg2, 60, true, cap);
    this->text(draw, right, x0 + digits + colon + 2 * gap, time_digits_y, type.hero,
               field == 1 ? color.accent : idle, 200, true, cap);
    if (field >= 0) {
      const int bar_x = field == 0 ? x0 : x0 + digits + colon + 2 * gap;
      rect(draw, bar_x + 6, time_digits_y + cap / 2 + 10, digits - 12, 4, 2, color.accent);
    }
    const char *hint;
    if (this->alarm_view_) {
      this->plate(draw, center, time_button_y, 150, 44, this->alarm_, true);
      this->text(draw, this->alarm_ ? "Wecker an" : "Wecker aus", center, time_button_y, type.label,
                 this->alarm_ ? color.onAccent : color.fg1, 140);
      hint = field == 0 ? "Drehen: Stunden" : field == 1 ? "Drehen: Minuten" : "Antippen, dann drehen";
    } else {
      // A ring keeps the reset button visible in every theme.
      const Ink reset = this->finished_ ? color.accent : color.fg1;
      circle(draw, time_reset_x, time_button_y, 24, transparent, this->finished_ ? color.accent : color.fg3, 2);
      this->icon(draw, Icon::STOP, time_reset_x, time_button_y, 22, reset);
      this->plate(draw, center + 8, time_button_y, 112, 44, this->running_, true);
      this->text(draw, this->running_ ? "Pause" : this->finished_ ? "Fertig" : "Start", center + 8,
                 time_button_y, type.label, this->running_ ? color.onAccent : color.fg1, 104);
      hint = this->running_ ? "Läuft" : field == 0 ? "Drehen: Minuten" : field == 1 ? "Drehen: Sekunden"
                                                                     : "Antippen, dann drehen";
    }
    this->text(draw, hint, center, 300, type.caption, field >= 0 ? color.fg1 : color.fg3, 240);
  }

  // beta.5 (test 3): a running timer or an armed alarm shows at the top of
  // every page, so it is never forgotten.
  void time_badge(Draw draw) const {
    if (draw.screen == Page::Time || draw.screen == Page::Radar) return;
    const bool timer = this->running_ || this->finished_;
    if (!timer && !this->alarm_) return;
    const auto &color = this->col();
    char value[24];
    char clock[8] = "", alarm[8] = "";
    if (timer) {
      if (this->finished_) snprintf(clock, sizeof(clock), "Fertig");
      else snprintf(clock, sizeof(clock), "%02d:%02d", std::clamp(this->timer_, 0, 5999) / 60,
                    std::clamp(this->timer_, 0, 5999) % 60);
    }
    // The small cover sits at the top of the media page: the badge moves
    // left of it and shows one value (the timer before the alarm).
    const bool cover = draw.screen == Page::Media && this->has_cover();
    const bool alarm_shown = this->alarm_ && !(cover && timer);
    if (alarm_shown) snprintf(alarm, sizeof(alarm), "%02d:%02d", this->alarm_hour_, this->alarm_minute_);
    snprintf(value, sizeof(value), "%s%s%s", clock, timer && alarm_shown ? " · " : "", alarm);
    const auto *font = this->type().caption;
    const int width = text_width(value, font, this->letter_space(font)) + 20;
    // Kept clear of the bezel: y 26 / x 61 were hidden under it (HIL dev20).
    const int y = cover ? 62 : 34;
    const int left = cover ? 140 - width : center - width / 2;
    const Ink ink = this->finished_ ? color.crit : color.accent;
    circle(draw, left + 7, y, 7, transparent, ink, 2);
    line(draw, {left + 7, y}, {left + 7, y - 4}, 2, ink);  // clock hands
    line(draw, {left + 7, y}, {left + 10, y}, 2, ink);
    this->text(draw, value, left + 20, y, font, ink, width, true);
  }

  void more(Draw draw) const {
    const auto &color = this->col();
    this->background(draw);
    this->domain_dots(draw);
    const struct { int x, y; Icon icon; const char *label; } links[]{
        {110, 125, Icon::RAIN, "Radar"}, {250, 125, Icon::SUN, "Fotos"},
        {110, 207, Icon::HOME, "Haus"}, {250, 207, Icon::PLUG, "System"}};
    if (!this->ha_) {  // Sonos Direkt: Photos and House need HA
      const int system_x = this->radar_direct_ ? 250 : center;
      if (this->radar_direct_) {  // beta.6: DWD radar for the weather place
        this->button(draw, 110, 150, touch_radius, Icon::RAIN, 27);
        this->text(draw, "Radar", 110, 192, this->type().caption, color.fg1, 112);
      }
      this->button(draw, system_x, 150, touch_radius, Icon::PLUG, 27);
      this->text(draw, "System", system_x, 192, this->type().caption, color.fg1, 112);
    }
    for (const auto &link : links) {
      if (!this->ha_) break;
      if (!this->house_ && link.icon == Icon::HOME) continue;
      const int x = !this->house_ && link.icon == Icon::PLUG ? center : link.x;
      this->button(draw, x, link.y, touch_radius, link.icon, 27);
      this->text(draw, link.label, x, link.y + 42, this->type().caption, color.fg1, 112);
    }
    // beta.11 (PW-UI-009): Buddy has no time button here any more;
    // Timer/Wecker is its own swipe page.
    if (this->profile_.buddy()) return;
    this->plate(draw, center, 292, 112, chip_height, false, true);
    this->text(draw, "Profile", center, 292, this->type().label, color.fg1, 105);
  }

  // beta.5 System page (2A): only what the knob itself needs; everything else
  // is in the web interface. Centred rows fit the round 360 px display.
  void system_screen(Draw draw) const {
    if (this->reset_.open()) {
      this->reset_screen(draw);
      return;
    }
    const auto &color = this->col();
    const auto &info = this->system_;
    this->background(draw, true);
    this->title(draw, Icon::PLUG, "System", 82);
    const auto *caption = this->type().caption;
    const auto status = [&](int y, bool ok, const char *label) {
      const int width = text_width(label, caption, this->letter_space(caption));
      const int start = center - (width + 18) / 2;
      circle(draw, start + 5, y, 5, ok ? color.ok : color.crit);
      this->text(draw, label, start + 18, y, caption, ok ? color.fg1 : color.fg2, 200, true);
    };
    int y = 118;
    status(y, info.wifi, "WLAN");
    this->text(draw, info.wifi && !info.ip.empty() ? info.ip.c_str() : "nicht verbunden", center, y + 24, caption,
               color.fg2, 240);
    y += 54;
    if (this->ha_) {
      status(y, info.ha, "Home Assistant");
      y += 28;
    }
    // beta.5: a long firmware name runs through instead of ending in "…".
    this->marquee(draw, info.version.c_str(), y, caption, color.fg3, 220);
    // beta.11 (PW-UI-010): turning here changes it; in the night window the
    // night target, which is what the display shows at that moment.
    char level[40];
    if (this->night_) snprintf(level, sizeof(level), "Nachthelligkeit %d %%", this->night_percent_);
    else snprintf(level, sizeof(level), "Helligkeit %d %%", this->backlight_scale_);
    this->text(draw, level, center, system_brightness_y, caption, color.fg1, 240);
    this->plate(draw, center, system_toggle_y, 156, chip_height, info.haptic, true);
    this->text(draw, info.haptic ? "Vibration an" : "Vibration aus", center, system_toggle_y, this->type().label,
               info.haptic ? color.onAccent : color.fg1, 150);
    // beta.5: back to More with the house, like every other auxiliary page.
    this->button(draw, center, system_home_y, 24, Icon::HOME, 22);
  }

  // beta.12 (PW-UI-011): factory reset dialog. The reset is offered only once
  // the knob is turned to the code shown; the house closes the dialog.
  void reset_screen(Draw draw) const {
    using Stage = FactoryReset::Stage;
    const auto &color = this->col();
    const auto &type = this->type();
    this->background(draw, true);
    this->title(draw, Icon::PLUG, "Werksreset", 82);
    if (this->reset_.stage == Stage::Waiting) {
      this->text(draw, "Wird zurückgesetzt …", center, 170, type.label, color.fg1, 260);
      this->text(draw, "Der Knopf startet neu.", center, 204, type.caption, color.fg2, 240);
      return;
    }
    if (this->reset_.stage == Stage::Failed) {
      this->text(draw, "Bridge antwortet nicht", center, 158, type.label, color.crit, 260);
      this->text(draw, "Nichts wurde gelöscht.", center, 192, type.caption, color.fg2, 240);
      this->text(draw, "Tippen zum Schließen", center, 220, type.caption, color.fg2, 240);
      this->button(draw, center, system_home_y, 24, Icon::HOME, 22);
      return;
    }
    const bool armed = this->reset_.armed();
    this->text(draw, "Löscht PIN, WLAN und", center, 114, type.caption, color.fg2, 240);
    this->text(draw, "alle Einstellungen.", center, 136, type.caption, color.fg2, 240);
    char hint[24];
    snprintf(hint, sizeof(hint), "Drehe auf %d", this->reset_.code);
    this->text(draw, hint, center, 162, type.label, color.fg1, 240);
    char dial[4];
    snprintf(dial, sizeof(dial), "%d", this->reset_.dial);
    this->hero(draw, dial, "", armed ? color.crit : color.fg2, 210);
    this->plate(draw, center, system_toggle_y, 176, chip_height, armed, armed);
    this->text(draw, "Zurücksetzen", center, system_toggle_y, type.label, armed ? color.onAccent : color.fg3, 166);
    this->button(draw, center, system_home_y, 24, Icon::HOME, 22);
  }

  // One line of text that scrolls when it is wider than max_width; tick()
  // redraws only its strip while it moves.
  void marquee(Draw draw, const char *value, int y, const lv_font_t *font, Ink ink, int max_width) const {
    const int width = text_width(value, font);
    if (width <= max_width) {
      this->marquee_y_ = -1;
      this->text(draw, value, center, y, font, ink, max_width);
      return;
    }
    this->marquee_y_ = y;
    const int gap = 48, period = width + gap;
    const uint32_t elapsed = lv_tick_get() - this->marquee_start_;
    // 1.5 s still at the start of each round, then 40 px/s.
    const uint32_t cycle = 1500 + static_cast<uint32_t>(period) * 25;
    const uint32_t phase = elapsed % cycle;
    const int offset = phase < 1500 ? 0 : static_cast<int>((phase - 1500) / 25);
    const auto pos = point(draw, center - max_width / 2, y - font->line_height / 2);
    lv_area_t clip{pos.x, pos.y, pos.x + max_width - 1, pos.y + font->line_height - 1};
    const lv_area_t saved = draw.layer->_clip_area;
    clip.x1 = std::max(clip.x1, saved.x1);
    clip.y1 = std::max(clip.y1, saved.y1);
    clip.x2 = std::min(clip.x2, saved.x2);
    clip.y2 = std::min(clip.y2, saved.y2);
    if (clip.x1 > clip.x2 || clip.y1 > clip.y2) return;
    draw.layer->_clip_area = clip;
    lv_draw_label_dsc_t descriptor;
    lv_draw_label_dsc_init(&descriptor);
    descriptor.text = value;
    descriptor.text_local = true;  // LVGL draws later: keep its own copy
    descriptor.font = font;
    descriptor.color = lv_color_hex(ink.rgb);
    descriptor.opa = opacity(draw, ink);
    for (int copy = 0; copy < 2; ++copy) {
      const int left = pos.x - offset + copy * period;
      const lv_area_t area{left, pos.y, left + width + 1, pos.y + font->line_height - 1};
      lv_draw_label(draw.layer, &descriptor, &area);
    }
    draw.layer->_clip_area = saved;
  }

  // beta.5: battery level at the bottom centre while not charging.
  void battery_caption(Draw draw) const {
    const auto &info = this->system_;
    if (info.battery < 0 || info.charging) return;
    if (this->page_ == Page::Standby || this->page_ == Page::Radar || this->page_ == Page::System) return;
    const auto &color = this->col();
    char value[8];
    snprintf(value, sizeof(value), "%d %%", info.battery);
    this->text(draw, value, center, 336, this->type().caption, info.battery <= 15 ? color.crit : color.fg3, 80);
  }

  void profile_screen(Draw draw) const {
    const auto &color = this->col();
    this->background(draw, true);
    this->title(draw, Icon::SUN, "Darstellung", 82);
    const int radius = this->profile_.theme() == 2 ? 4 : this->profile_.theme() == 1 ? 9 : 32;
    rect(draw, 46, 148, 268, 64, radius, color.surfaceHi, color.accent, 2);
    for (int i = std::max(0, this->profile_focus_ - 1); i <= std::min(9, this->profile_focus_ + 1); ++i) {
      const bool selected = i == this->profile_focus_;
      const int y = 180 + 64 * (i - this->profile_focus_);
      this->text(draw, profiles[i].data(), center, y,
                 !selected ? this->type().caption
                 : text_width(profiles[i].data(), this->type().title, this->letter_space(this->type().title)) <= 200
                     ? this->type().title : this->type().label,
                 selected ? color.fg1 : color.fg2, 220);
      if (i == this->profile_.index)
        circle(draw, 69, y, 4, color.accent);
    }
    this->dots(draw, 10, this->profile_focus_, 302);
  }

  void render(Draw draw) const {
    const auto &geom = this->geometry();
    draw.screen = this->page_;
    draw.value = this->value_;
    draw.focus = this->focus_;
    if (this->transition_ != 0 && geom.motion != Motion::Sweep) {
      const float progress = std::min(1.0f, lv_tick_elaps(this->transition_) / static_cast<float>(geom.screen_ms));
      const float rest = 1 - progress;
      const float eased = 1 - rest * rest * rest;
      Draw outgoing = draw;
      outgoing.screen = this->previous_;
      outgoing.value = this->previous_value_;
      outgoing.focus = this->previous_focus_;
      if (geom.motion == Motion::Slide) {
        outgoing.x -= static_cast<int>(this->direction_ * 360 * eased);
        draw.x += static_cast<int>(this->direction_ * 360 * (1 - eased));
      } else {
        draw.opacity = static_cast<uint8_t>(255 * eased);
        if (geom.motion == Motion::Scale) draw.scale = 0.92f + 0.08f * eased;
      }
      this->render_page(outgoing);
    }
    this->render_page(draw);
  }

  void render_page(Draw draw) const {
    // beta.13 (PW-UI-013): only while the clock itself is drawn; the other
    // page of a transition and palette() keep the chosen profile.
    this->night_look_ = this->night_ && draw.screen == Page::Standby;
    this->draw_screen(draw);
    this->night_look_ = false;
  }

  void draw_screen(Draw draw) const {
    switch (draw.screen) {
      case Page::Light: this->light_screen(draw); break;
      case Page::Media: this->media_screen(draw); break;
      case Page::Weather: this->weather_screen(draw); break;
      case Page::Standby: this->standby_screen(draw); break;
      case Page::Menu: this->menu(draw); break;
      case Page::More: this->more(draw); break;
      case Page::Time: this->time_screen(draw); break;
      case Page::Profiles: this->profile_screen(draw); break;
      case Page::Avatars: this->avatar_screen(draw); break;
      case Page::System: this->system_screen(draw); break;
      case Page::Radar: break;
    }
    this->time_badge(draw);
    this->battery_caption(draw);
  }

  static void cover_volume_event(lv_event_t *event) {
    auto *display = static_cast<Display *>(lv_event_get_user_data(event));
    lv_area_t coords;
    lv_obj_get_coords(display->cover_volume_, &coords);
    Draw draw{lv_event_get_layer(event), coords.x1, coords.y1, LV_OPA_COVER};
    draw.screen = Page::Media;
    draw.value = display->cover_volume_value_ / 100.0f;
    display->indicator(draw, display->col().media, true, true, false);
  }
  static void draw_event(lv_event_t *event) {
    auto *display = static_cast<Display *>(lv_event_get_user_data(event));
    lv_area_t coords;
    lv_obj_get_coords(display->object_, &coords);
    display->render({lv_event_get_layer(event), coords.x1, coords.y1, LV_OPA_COVER});
  }
};

inline Display display;
inline Rotary rotary;

inline Icon weather_icon(const std::string &condition) {
  if (condition == "sunny") return Icon::SUN;
  if (condition == "clear-night") return Icon::MOON;
  if (condition == "partlycloudy") return Icon::CLOUDSUN;
  if (condition == "rainy" || condition == "pouring") return Icon::RAIN;
  if (condition == "lightning" || condition == "lightning-rainy") return Icon::BOLT;
  if (condition == "snowy" || condition == "snowy-rainy" || condition == "hail") return Icon::SNOW;
  if (condition == "cloudy" || condition == "fog" || condition == "windy" || condition == "windy-variant")
    return Icon::CLOUD;
  return Icon::ALERT;
}

}  // namespace orbit
