#!/usr/bin/perl
# Runs libzoronp.dylib inside /usr/bin/perl, which macOS lets use MediaRemote (see nowplaying.m).
# Usage: /usr/bin/perl nowplaying.pl /path/to/libzoronp.dylib get
#        /usr/bin/perl nowplaying.pl /path/to/libzoronp.dylib stream   (a line on every change, forever)
#        /usr/bin/perl nowplaying.pl /path/to/libzoronp.dylib play|pause|toggle|next|previous
use strict;
use warnings;
use DynaLoader;
use File::Spec;

my ($lib, $cmd) = @ARGV;
die "usage: nowplaying.pl LIB get|stream|play|pause|toggle|next|previous\n"
  unless $lib && $cmd && $cmd =~ /^(get|stream|play|pause|toggle|next|previous)$/;
$lib = File::Spec->rel2abs($lib);  # /usr/bin/perl is hardened: it loads libraries by absolute path only
my $handle = DynaLoader::dl_load_file($lib, 0) or die "can't load $lib: " . DynaLoader::dl_error() . "\n";
my $name = $cmd eq "get" ? "zoro_get" : $cmd eq "stream" ? "zoro_stream" : "zoro_send";
$ENV{ZORO_NP_COMMAND} = $cmd unless $cmd eq "get" || $cmd eq "stream";
my $sym = DynaLoader::dl_find_symbol($handle, $name) or die "no $name in $lib\n";
DynaLoader::dl_install_xsub("main::run", $sym);
run();
