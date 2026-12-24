#!/usr/bin/env node
// Run one browser twin (static/js/local/<tool>.js) under node, on the very
// qpdf.wasm the page loads. Used by scripts/check_local_tools.py to compare
// them with the server's; handy on its own too:
//
//   node scripts/local_tool.js rotate book.pdf out/ '{"angle": 180}'
//   node scripts/local_tool.js merge a.pdf out/ '{}' b.pdf c.pdf
//
// pdf_to_images is not here: it draws on a canvas, which node has none of.
//
// Prints { result , files: [ { name , pages , ... } ] } as JSON.
const fs = require( "fs" );
const path = require( "path" );

const root = path.join( __dirname , ".." );
const local = path.join( root , "static" , "js" , "local" );
const createQpdf = require( path.join( root , "static" , "vendor" , "qpdf" , "qpdf.js" ) );
const { LocalSplit , LocalQpdf } = require( path.join( local , "split_bookmarks.js" ) );
global.LocalSplit = LocalSplit;
global.LocalPages = require( path.join( local , "pages.js" ) ).LocalPages;
global.LocalCut = require( path.join( local , "cut.js" ) ).LocalCut;
global.LocalSplitPages = require( path.join( local , "split_pages.js" ) ).LocalSplitPages;
Object.assign( global , require( path.join( local , "wm_core.js" ) ) , require( path.join( local , "remove_watermarks.js" ) ) );
for ( const name of [ "text" , "images_to_pdf" , "grey_jpeg" , "grayscale" , "drawing" ] ) Object.assign( global , require( path.join( local , name + ".js" ) ) );
const TOOLS = {
  extract_pages: require( path.join( local , "extract_pages.js" ) ).LocalExtractPages,
  delete_pages: require( path.join( local , "delete_pages.js" ) ).LocalDeletePages,
  split_pages: require( path.join( local , "split_pages.js" ) ).LocalSplitPages,
  rotate: require( path.join( local , "rotate.js" ) ).LocalRotate,
  compress: require( path.join( local , "compress.js" ) ).LocalCompress,
  split_size: require( path.join( local , "split_size.js" ) ).LocalSplitSize,
  split_text: require( path.join( local , "split_text.js" ) ).LocalSplitText,
  merge: require( path.join( local , "merge.js" ) ).LocalMerge,
  alternate_mix: require( path.join( local , "alternate_mix.js" ) ).LocalAlternateMix,
  visual_combine: require( path.join( local , "visual_combine.js" ) ).LocalVisualCombine,
  extract_text: require( path.join( local , "extract_text.js" ) ).LocalExtractText,
  grayscale: require( path.join( local , "grayscale.js" ) ).LocalGrayscale,
  images_to_pdf: LocalImages,
  crop: require( path.join( local , "crop.js" ) ).LocalCrop,
  protect: require( path.join( local , "protect.js" ) ).LocalProtect,
  unprotect: require( path.join( local , "unprotect.js" ) ).LocalUnprotect,
  repair: require( path.join( local , "repair.js" ) ).LocalRepair,
  reverse_pages: require( path.join( local , "reverse_pages.js" ) ).LocalReverse,
  add_blank_pages: require( path.join( local , "add_blank_pages.js" ) ).LocalAddBlank,
  remove_blank_pages: require( path.join( local , "remove_blank_pages.js" ) ).LocalRemoveBlank,
  resize_pages: require( path.join( local , "resize_pages.js" ) ).LocalResize,
  split_spreads: require( path.join( local , "split_spreads.js" ) ).LocalSpreads,
  n_up: require( path.join( local , "n_up.js" ) ).LocalNUp,
  booklet: require( path.join( local , "n_up.js" ) ).LocalBooklet,
  page_numbers: require( path.join( local , "page_numbers.js" ) ).LocalPageNumbers,
  add_watermark: require( path.join( local , "add_watermark.js" ) ).LocalAddWatermark,
  edit_metadata: require( path.join( local , "edit_metadata.js" ) ).LocalMetadata,
  add_bookmarks: require( path.join( local , "add_bookmarks.js" ) ).LocalAddBookmarks,
  flatten: require( path.join( local , "flatten.js" ) ).LocalFlatten,
  clean: require( path.join( local , "clean.js" ) ).LocalClean,
  linearize: require( path.join( local , "linearize.js" ) ).LocalLinearize,
  extract_attachments: require( path.join( local , "extract_attachments.js" ) ).LocalAttachments,
  extract_images: require( path.join( local , "extract_images.js" ) ).LocalExtractImages,
  remove_watermarks: { run: ( ...args ) => require( path.join( local , "remove_watermarks.js" ) ).LocalWatermarks.run( ...args ) },
};

async function main() {
  const [ tool , source , outDir , optionsText , ...more ] = process.argv.slice( 2 );
  if ( !TOOLS[ tool ] || !source || !outDir ) {
    console.error( "Usage: node scripts/local_tool.js <" + Object.keys( TOOLS ).join( "|" ) + "> <pdf> <out-dir> [options-json [more-files...]]" );
    process.exit( 2 );
  }
  fs.mkdirSync( outDir , { recursive: true } );
  const qpdf = await LocalQpdf.load( createQpdf );
  const FS = qpdf.module.FS;
  const sources = [ source , ...more ].map( ( file , index ) => {
    const folder = "/in" + ( index || "" );
    FS.mkdir( folder );
    FS.mount( FS.filesystems.NODEFS , { root: path.dirname( path.resolve( file ) ) } , folder );
    return { path: folder + "/" + path.basename( file ) , name: path.basename( file ) };
  } );
  FS.mkdir( "/work" );
  FS.mount( FS.filesystems.NODEFS , { root: path.resolve( outDir ) } , "/work" );
  const files = [];
  const result = await TOOLS[ tool ].run( qpdf , sources[ 0 ].path , "/work" , JSON.parse( optionsText || "{}" ) , {
    sources,
    progress() {},
    cancelled: () => false,
    async output( name , made , meta ) {
      fs.renameSync( path.join( outDir , path.basename( made ) ) , path.join( outDir , name ) );
      files.push( Object.assign( { name: name } , meta ) );
    },
  } , path.basename( source ) );
  console.log( JSON.stringify( { result , files } ) );
  // qpdf's own exit code (3: done, with warnings) is not this script's.
  process.exitCode = 0;
}

main().catch( ( error ) => {
  console.error( error.message + ( error.detail ? ": " + error.detail : "" ) );
  process.exit( 1 );
} );
